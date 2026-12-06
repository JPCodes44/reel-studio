from reelcut.core.model import Clip, Project
from reelcut.core.render import clips


def test_framing_covers_then_zooms_and_pans():
    c = Clip("/a.mp4", out=1.0, width=2160, height=3840)
    assert clips.framing_filter(c) == "scale=1080:1920:flags=lanczos,crop=1080:1920:0:0"
    c.zoom, c.pan_x = 2.0, 1.0
    assert clips.framing_filter(c) == "scale=2160:3840:flags=lanczos,crop=1080:1920:1080:960"


def test_atempo_splits_slow_speeds():
    assert clips.atempo_chain(0.25) == "atempo=0.5,atempo=0.5"
    assert clips.atempo_chain(2.0) == "atempo=2"
    assert clips.atempo_chain(0.75) == "atempo=0.75"


def test_photo_motion_and_inputs():
    photo = Clip("/p.png", out=2.5, still=True, audio=False, motion="zoom-in", source_duration=30, width=2160, height=3840)
    assert "zoompan=z='1+0.12*on/75'" in clips.motion_filter(photo, 30)
    assert clips.still_input_args(photo, 30) == ["-loop", "1", "-framerate", "30", "-t", "2.6"]
    assert clips.input_args(photo, 30)[-2:] == ["-i", "/p.png"]
    chain = clips.clip_video_chain(photo, "[0:v]", 30)
    assert chain.startswith("[0:v]trim=duration=2.5,setpts=PTS-STARTPTS,scale=1080:1920")
    assert chain.endswith(",setsar=1,fps=30,format=yuv420p")


def test_video_chain_trims_and_speeds():
    c = Clip("/a.mp4", in_=1.0, out=3.0, speed=2.0, width=1080, height=1920)
    assert clips.clip_video_chain(c, "[1:v]", 60) == (
        "[1:v]trim=start=1:end=3,setpts=(PTS-STARTPTS)/2,scale=1080:1920:flags=lanczos,"
        "crop=1080:1920:0:0,setsar=1,fps=60,format=yuv420p")


def two_clip_project(transition=None):
    p = Project()
    p.clips.append(Clip("/a.mp4", out=2.0, source_duration=5.0, transition=transition))
    p.clips.append(Clip("/b.mp4", out=2.0, source_duration=5.0, audio=False))
    return p


def test_join_without_transitions_is_one_concat():
    assert clips.join_clips(two_clip_project(), True, True) == ["[v0][a0][v1][a1]concat=n=2:v=1:a=1[vcat][acat]"]


def test_join_with_a_transition_uses_xfade_at_the_next_start():
    out = clips.join_clips(two_clip_project("dip-black"), True, True)
    assert out == ["[v0][v1]xfade=transition=fadeblack:duration=0.5:offset=1.5[vcat]",
                   "[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[acat]"]


def test_silent_clip_gets_generated_silence():
    chains = clips.clip_chains(two_clip_project(), True, True, clips.AUDIO_FORMAT)
    assert chains[1] == f"[0:a]atrim=start=0:end=2,asetpts=PTS-STARTPTS,{clips.AUDIO_FORMAT}[a0]"
    assert chains[3] == f"anullsrc=r=48000:cl=stereo,atrim=duration=2,{clips.AUDIO_FORMAT}[a1]"
