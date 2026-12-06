from reelcut.core.model import Clip, Effect, Placement, Project, Text, Track
from reelcut.core.render import fx, graph


def project():
    p = Project()
    p.clips.append(Clip("/a.mp4", out=2.0, source_duration=5.0, width=1080, height=1920, id="clip_a"))
    p.clips.append(Clip("/b.mp4", out=2.0, source_duration=5.0, width=1080, height=1920, id="clip_b"))
    return p


def fc(args):
    return args[args.index("-filter_complex") + 1]


def test_vignette_effect_chain():
    e = Effect("vignette", start=1.0, end=2.5, intensity=0.6)
    assert fx.effect_chain(e, "[vcat]", "[vfx]", 0, 30) == [
        "[vcat]split[fxb0][fxw0]", "[fxw0]vignette=angle=0.58[fxd0]",
        "[fxb0][fxd0]overlay=enable='between(t,1,2.5)'[vfx]"]


def test_every_effect_kind_builds():
    for kind in ("shake", "zoom-pulse", "strobe", "vhs", "rgb-split", "glitch", "vignette", "blur", "grain",
                 "mono-flicker", "invert", "mirror", "light-trails"):
        out = fx.effect_chain(Effect(kind), "[in]", "[out]", 3, 30)
        assert out[-1].endswith("[out]")


def test_body_backdrop_statements():
    c = Clip("/a.mp4", out=2.0, body="backdrop", body_amount=0.5)
    s = fx.body_statements(c, "[vb0]", "[5:v]", "[v0]", 0, 30)
    assert s[0] == "[5:v]setpts=PTS-STARTPTS,fps=30,settb=1/30,scale=1080:1920:flags=bicubic,format=gbrp[bmask0]"
    assert s[-1] == "[bbg0][bpic0][bmask0]maskedmerge,format=yuv420p,fps=30,settb=1/30[v0]"


def test_export_args_basic_shape():
    p = project()
    args = graph.export_args(p, graph.Assets(output="/out.mp4"))
    assert args[:6] == ["-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"]
    g = fc(args)
    assert g.endswith("loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    assert "[vcat]null[vout]" in g
    assert args[args.index("-c:v") + 1] == "h264_nvenc"
    assert args[args.index("-r") + 1] == "30" and args[args.index("-g") + 1] == "60"
    assert args[-3:] == ["-t", "4", "/out.mp4"]


def test_libx264_fallback_args():
    args = graph.export_args(project(), graph.Assets(output="/o.mp4", encoder="libx264"))
    assert args[args.index("-c:v") + 1] == "libx264" and args[args.index("-crf") + 1] == "17"


def test_music_ducks_under_the_clips():
    p = project()
    p.music.path = "/song.m4a"
    g = fc(graph.export_args(p, graph.Assets(output="/o.mp4")))
    assert "[2:a]atrim=start=0:duration=4,asetpts=PTS-STARTPTS,volume=0.35," in g
    assert "[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked]" in g


def test_look_text_and_luts_in_order():
    p = project()
    p.look.exposure = 0.4
    p.look.temperature = 0.2
    assets = graph.Assets(output="/o.mp4", ass_file="captions.ass", filter_file="filter.cube",
                          grade_file="grade.cube", lut_file="look.cube")
    g = fc(graph.export_args(p, assets))
    assert ("[vcat]eq=brightness=0.1:contrast=1:saturation=1,colortemperature=temperature=6000,"
            "lut3d=file=grade.cube:interp=tetrahedral,lut3d=file=filter.cube:interp=tetrahedral,"
            "lut3d=file=look.cube,format=yuv444p,ass=filename=captions.ass,"
            "scale=flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p[vout]") in g


def test_overlay_clip_is_placed_and_timed():
    p = project()
    t = Track(kind="overlay")
    t.items.append(Clip("/c.mp4", out=1.0, source_duration=5.0, width=1080, height=1920,
                        place=Placement(start=1.0, scale=0.5, x=0.25, y=0.25)))
    p.tracks.append(t)
    args = graph.export_args(p, graph.Assets(output="/o.mp4"))
    g = fc(args)
    assert ",scale=540:960:flags=lanczos,setpts=PTS+1/TB[ly0]" in g
    assert "[vcat][ly0]overlay=x=0:y=0:eof_action=pass:enable='between(t,1,2)'[vlay]" in g
    assert "amix=inputs=2:duration=first:normalize=0[alay]" in g
    assert args.count("-i") == 3


def test_fisheye_image_is_an_input_with_alpha_fades():
    p = project()
    p.texts.append(Text(text="Bend", style="fisheye", start=0.5, end=2.0, animation="fade", id="txt_f"))
    assets = graph.Assets(output="/o.mp4", text_images={"txt_f": "/work/text0.png"})
    args = graph.export_args(p, assets)
    i = args.index("/work/text0.png")
    assert args[i - 7:i + 1] == ["-loop", "1", "-framerate", "30", "-t", "2.1", "-i", "/work/text0.png"]
    g = fc(args)
    assert "[2:v]format=rgba,fade=t=in:st=0.5:d=0.25:alpha=1,fade=t=out:st=1.85:d=0.15:alpha=1[ft0]" in g


def test_frame_args_seek_the_output():
    args = graph.frame_args(project(), graph.Assets(), 1.0, "frame.png", 540)
    assert args[-5:] == ["-ss", "1", "-frames:v", "1", "frame.png"]
    assert ",scale=540:-2[vout]" in fc(args)


def test_export_args_full_size_has_no_extra_scale():
    args = graph.export_args(project(), graph.Assets(output="/out.mp4", encoder="libx264"))
    assert ":-2[vout]" not in fc(args)
    assert args[args.index("-preset") + 1] == "medium"
    assert args[args.index("-crf") + 1] == "17"


def test_export_args_draft_width_scales_and_encodes_fast():
    args = graph.export_args(project(), graph.Assets(output="/out.mp4", encoder="libx264", width=540))
    assert ",scale=540:-2[vout]" in fc(args)
    assert args[args.index("-preset") + 1] == "veryfast"
    assert args[args.index("-crf") + 1] == "23"
