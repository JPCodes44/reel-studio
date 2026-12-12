"""Storyboards page: scene-by-scene plans with photos, and the image library of ~/Pictures and ~/Downloads."""

import json
import os
import shutil
from pathlib import Path

import pytest

from reelcut.studio import storyboards


@pytest.fixture
def home(tmp_path, monkeypatch, media):
    """A home folder with three images: an old and a new one in Pictures, one in Downloads."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for rel in ("Pictures/shots/old.png", "Pictures/new.png", "Downloads/ref.png", "Downloads/.hidden/secret.png"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(media["photo"], tmp_path / rel)
    (tmp_path / "Downloads/notes.txt").write_text("not an image")
    (tmp_path / "Downloads/ref.png").write_bytes((tmp_path / "Downloads/ref.png").read_bytes() + b"x")  # its own content
    born = {"Pictures/shots/old.png": 100.0, "Downloads/ref.png": 200.0, "Pictures/new.png": 300.0}
    monkeypatch.setattr(storyboards, "_born", lambda paths: [born[p.relative_to(tmp_path).as_posix()] for p in paths])
    return tmp_path


def _scene(id, text, images=()):
    return {"id": id, "text": text, **{k: "" for k in storyboards.SCENE_FIELDS}, "ai": False, "images": list(images)}


def _new(client, title="Dog ad"):
    status, data = client.post("/api/storyboard/new", {"title": title})
    assert status == 200
    return data["slug"], data["storyboard"]


def test_create_save_and_reload(client, studio):
    slug, board = _new(client)
    assert slug == "dog-ad" and board["title"] == "Dog ad" and len(board["scenes"]) == 1
    assert _new(client)[0] == "dog-ad-2"
    scenes = [_scene("aaaa1111", "A dog wakes up."), {**_scene("bbbb2222", "It finds the bowl empty."), "length": "5 s", "camera": "Close-up, slow push in", "says": "\"Again?\"", "ai": True}]
    status, _ = client.post("/api/storyboard/save", {"slug": slug, "title": "  Dog   ad v2 ", "scenes": scenes})
    assert status == 200
    _, data = client.get(f"/api/storyboard?slug={slug}")
    assert data["storyboard"]["title"] == "Dog ad v2" and data["storyboard"]["scenes"] == scenes
    assert data["storyboard"]["dir"] == str(studio / "storyboards/dog-ad")
    assert json.loads((studio / "storyboards/dog-ad/board.json").read_text())["scenes"] == scenes
    _, listing = client.get("/api/storyboards")
    assert listing["storyboards"][0] | {"modified": 0} == {"slug": "dog-ad", "title": "Dog ad v2", "scenes": 2, "modified": 0, "image": None}


@pytest.mark.parametrize("scenes", [
    "nope",
    [{"id": "UPPER", "text": ""}],
    [{"id": "a", "text": ""}, {"id": "a", "text": ""}],
    [{"id": "a", "text": 5}],
    [{"id": "a", "text": "", "camera": ["wide"]}],
    [{"id": "a", "text": "", "ai": "yes"}],
    [{"id": "a", "text": "", "images": ["../../board.json"]}],
    [{"id": "a", "text": "", "images": ["0123456789abcdef.png"]}],  # well named, but not in the storyboard
])
def test_save_refuses_bad_scenes(client, scenes):
    slug, board = _new(client)
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "x", "scenes": scenes})[0] == 400
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["scenes"] == board["scenes"]


def test_unknown_and_bad_slugs(client):
    assert client.get("/api/storyboard?slug=nope")[0] == 400
    assert client.get("/api/storyboard?slug=../reels")[0] == 400
    assert client.post("/api/storyboard/save", {"slug": "nope", "title": "x", "scenes": []})[0] == 400
    assert client.post("/api/storyboard/new", {"title": "!!!"})[1]["slug"] == "storyboard"


def test_library_is_newest_added_first(client, home):
    _, data = client.get("/api/storyboard/library")
    assert [(i["source"], i["rel"]) for i in data["images"]] == [("pictures", "new.png"), ("downloads", "ref.png"), ("pictures", "shots/old.png")]
    assert data["total"] == 3
    _, only = client.get("/api/storyboard/library?source=downloads")
    assert [i["rel"] for i in only["images"]] == ["ref.png"]
    _, page = client.get("/api/storyboard/library?offset=1&limit=1")
    assert [i["rel"] for i in page["images"]] == ["ref.png"] and page["total"] == 3
    assert client.get("/api/storyboard/library?source=etc")[0] == 400
    status, jpg = client.get(data["images"][0]["thumb"])
    assert status == 200 and jpg[:2] == b"\xff\xd8"


def test_birth_time_falls_back_to_modified(tmp_path, monkeypatch, media):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    (tmp_path / "Pictures").mkdir()
    for name, mtime in (("a.png", 50), ("b.png", 90)):
        shutil.copy(media["photo"], tmp_path / "Pictures" / name)
        os.utime(tmp_path / "Pictures" / name, (mtime, mtime))
    monkeypatch.setattr(storyboards, "_born", lambda paths: [0.0] * len(paths))
    assert [(i["rel"], i["added"]) for i in storyboards.library()] == [("b.png", 90.0), ("a.png", 50.0)]
    monkeypatch.undo()
    assert all(t > 0 for t in storyboards._born([Path(media["photo"])]))  # the real stat call answers


def test_attach_copies_the_image(client, studio, home):
    slug, board = _new(client)
    scene = board["scenes"][0]["id"]
    status, data = client.post("/api/storyboard/attach", {"slug": slug, "scene": scene, "source": "pictures", "rel": "new.png"})
    assert status == 200
    name = data["name"]
    assert data["storyboard"]["scenes"][0]["images"] == [name] and name.endswith(".png")
    copy = studio / "storyboards" / slug / "images" / name
    assert copy.read_bytes() == (home / "Pictures/new.png").read_bytes()
    # the same picture again (here from another folder) is stored and listed once
    _, again = client.post("/api/storyboard/attach", {"slug": slug, "scene": scene, "source": "pictures", "rel": "shots/old.png"})
    assert again["name"] == name and again["storyboard"]["scenes"][0]["images"] == [name]
    (home / "Pictures/new.png").unlink()  # cleaning up the source leaves the storyboard whole
    status, png = client.get(f"/api/storyboard/image?slug={slug}&name={name}")
    assert status == 200 and png[:4] == b"\x89PNG"
    assert client.get(f"/api/storyboard/image?slug={slug}&name={name}&thumb=1")[1][:2] == b"\xff\xd8"
    assert client.get("/api/storyboards")[1]["storyboards"][0]["image"] == name


@pytest.mark.parametrize("body", [
    {"source": "pictures", "rel": "../Downloads/ref.png"},
    {"source": "pictures", "rel": "/etc/passwd"},
    {"source": "downloads", "rel": "notes.txt"},
    {"source": "downloads", "rel": "missing.png"},
    {"source": "home", "rel": "Pictures/new.png"},
    {"source": "pictures", "rel": "new.png", "scene": "nosuchscene"},
])
def test_attach_refuses(client, home, body):
    slug, board = _new(client)
    status, _ = client.post("/api/storyboard/attach", {"slug": slug, "scene": board["scenes"][0]["id"], **body})
    assert status == 400
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["scenes"][0]["images"] == []
    assert client.get(f"/api/storyboard/thumb?source={body['source']}&rel={body['rel']}")[0] == (200 if "scene" in body else 400)


def test_save_moves_photos_and_drops_unused_copies(client, studio, home):
    slug, board = _new(client)
    first = board["scenes"][0]["id"]
    a = client.post("/api/storyboard/attach", {"slug": slug, "scene": first, "source": "pictures", "rel": "new.png"})[1]["name"]
    b = client.post("/api/storyboard/attach", {"slug": slug, "scene": first, "source": "downloads", "rel": "ref.png"})[1]["name"]
    assert a != b
    scenes = [{"id": first, "text": "one", "images": []}, {"id": "second", "text": "two", "images": [a]}]
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes})[0] == 200
    assert sorted(p.name for p in (studio / "storyboards" / slug / "images").iterdir()) == [a]
    assert client.get(f"/api/storyboard/image?slug={slug}&name={b}")[0] == 400


def test_delete_moves_to_trash(client, studio):
    slug, _ = _new(client)
    status, data = client.post("/api/storyboard/delete", {"slug": slug})
    assert status == 200 and client.get("/api/storyboards")[1]["storyboards"] == []
    assert (Path(data["trash"]) / "board.json").is_file() and Path(data["trash"]).parent == studio / ".trash/storyboards"
    assert client.post("/api/storyboard/delete", {"slug": slug})[0] == 400


@pytest.fixture
def songs(tmp_path, monkeypatch, media):
    """A home folder with a song in Videos and a newer one in Downloads."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for rel in ("Videos/songs/old.m4a", "Downloads/new.m4a", "Pictures/cover.m4a"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(media["song"], tmp_path / rel)
    (tmp_path / "Downloads/new.m4a").write_bytes((tmp_path / "Downloads/new.m4a").read_bytes() + b"x")
    shutil.copy(media["photo"], tmp_path / "Downloads/ref.png")
    born = {"Videos/songs/old.m4a": 100.0, "Downloads/new.m4a": 200.0, "Downloads/ref.png": 300.0}
    monkeypatch.setattr(storyboards, "_born", lambda paths: [born[p.relative_to(tmp_path).as_posix()] for p in paths])
    return tmp_path


def test_audio_library(client, songs):
    _, data = client.get("/api/storyboard/library?kind=audio")
    assert [(i["source"], i["rel"]) for i in data["images"]] == [("downloads", "new.m4a"), ("videos", "songs/old.m4a")]
    assert [i["rel"] for i in client.get("/api/storyboard/library?kind=audio&source=videos")[1]["images"]] == ["songs/old.m4a"]
    assert [i["rel"] for i in client.get("/api/storyboard/library")[1]["images"]] == ["ref.png"]  # images stay images
    assert client.get("/api/storyboard/library?kind=audio&source=pictures")[0] == 400
    assert client.get("/api/storyboard/library?kind=video")[0] == 400
    status, sound = client.get(data["images"][0]["url"])
    assert status == 200 and sound == (songs / "Downloads/new.m4a").read_bytes()
    assert client.get("/api/storyboard/audio?source=downloads&rel=ref.png")[0] == 400
    assert client.get("/api/storyboard/audio?source=videos&rel=../Downloads/new.m4a")[0] == 400


def test_music_for_the_whole_storyboard(client, studio, songs):
    slug, board = _new(client)
    assert board["music"] is None and client.get(f"/api/storyboard/music/file?slug={slug}")[0] == 400
    status, data = client.post("/api/storyboard/music", {"slug": slug, "source": "videos", "rel": "songs/old.m4a"})
    assert status == 200
    music = data["storyboard"]["music"]
    assert music["name"] == "old.m4a" and music["file"].endswith(".m4a")
    folder = studio / "storyboards" / slug / "music"
    assert (folder / music["file"]).read_bytes() == (songs / "Videos/songs/old.m4a").read_bytes()
    # saving the scenes keeps the music; the source can go
    scenes = [_scene("aaaa1111", "A dog wakes up.")]
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes})[1]["storyboard"]["music"] == music
    (songs / "Videos/songs/old.m4a").unlink()
    status, sound = client.get(f"/api/storyboard/music/file?slug={slug}")
    assert status == 200 and sound == (folder / music["file"]).read_bytes()
    # another track takes its place; refused ones change nothing
    _, data = client.post("/api/storyboard/music", {"slug": slug, "source": "downloads", "rel": "new.m4a"})
    second = data["storyboard"]["music"]
    assert second["name"] == "new.m4a" and [p.name for p in folder.iterdir()] == [second["file"]]
    for bad in ({"source": "downloads", "rel": "ref.png"}, {"source": "pictures", "rel": "cover.m4a"}, {"source": "videos", "rel": "../Downloads/new.m4a"}):
        assert client.post("/api/storyboard/music", {"slug": slug, **bad})[0] == 400
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["music"] == second
    # and off again
    assert client.post("/api/storyboard/music", {"slug": slug})[1]["storyboard"]["music"] is None
    assert not folder.exists() and client.get(f"/api/storyboard/music/file?slug={slug}")[0] == 400
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["scenes"] == scenes


def test_setup_of_the_whole_reel(client, studio, home):
    slug, board = _new(client)
    assert board["setup"] == storyboards.empty_setup()
    scenes = board["scenes"]
    # photos go to the setup itself ("refs") and to a character, once the character is saved
    ref = client.post("/api/storyboard/attach", {"slug": slug, "scene": "refs", "source": "pictures", "rel": "new.png"})[1]["name"]
    setup = {**storyboards.empty_setup(), "idea": "A dog learns to cook.", "where": "A sunny kitchen, morning.", "images": [ref],
             "characters": [{"id": "rex00001", "name": "Rex", "text": "Golden retriever, red bandana.", "images": []}]}
    status, data = client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "setup": setup})
    assert status == 200 and data["storyboard"]["setup"] == setup
    face = client.post("/api/storyboard/attach", {"slug": slug, "scene": "rex00001", "source": "downloads", "rel": "ref.png"})[1]["name"]
    setup["characters"][0]["images"] = [face]
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["setup"] == setup
    assert client.get("/api/storyboards")[1]["storyboards"][0]["image"] == face
    # a save without a setup (an older caller) keeps it, and its photos
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes})[1]["storyboard"]["setup"] == setup
    assert sorted(p.name for p in (studio / "storyboards" / slug / "images").iterdir()) == sorted([ref, face])
    # refused: unknown photos, an id a scene has, the reserved id, text that is not text
    for bad in ({**setup, "images": ["0123456789abcdef.png"]}, {**setup, "idea": 5}, "nope",
                {**setup, "characters": [{"id": scenes[0]["id"], "name": "Twin"}]},
                {**setup, "characters": [{"id": "refs", "name": "Refs"}]},
                {**setup, "characters": [{"id": "a"}, {"id": "a"}]}):
        assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "setup": bad})[0] == 400
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": [{"id": "refs", "text": ""}]})[0] == 400
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": [{"id": "rex00001", "text": ""}]})[0] == 400
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["setup"] == setup
    # removing the character drops its photo
    setup["characters"] = []
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "setup": setup})[0] == 200
    assert [p.name for p in (studio / "storyboards" / slug / "images").iterdir()] == [ref]


def test_storyboard_from_before_the_setup_still_opens(client, studio):
    (studio / "storyboards/old").mkdir(parents=True)
    (studio / "storyboards/old/board.json").write_text(json.dumps({"title": "Old", "scenes": [{"id": "a", "text": "hi", "images": []}]}))
    board = client.get("/api/storyboard?slug=old")[1]["storyboard"]
    assert board["setup"] == storyboards.empty_setup() and board["music"] is None and board["scenes"] == [_scene("a", "hi")]


def _data_url(path, mime="image/png"):
    import base64

    return f"data:{mime};base64," + base64.b64encode(Path(path).read_bytes()).decode()


def test_import_a_picture_dragged_from_a_web_page(client, studio, media, monkeypatch):
    slug, board = _new(client)
    scene = board["scenes"][0]["id"]
    photo = Path(media["photo"]).read_bytes()
    # as the page showed it: a data: URL, here into the setup's reference photos
    status, data = client.post("/api/storyboard/import", {"slug": slug, "scene": "refs", "sources": [_data_url(media["photo"])]})
    assert status == 200 and data["storyboard"]["setup"]["images"] == [data["name"]] and data["name"].endswith(".png")
    assert (studio / "storyboards" / slug / "images" / data["name"]).read_bytes() == photo
    # by address: the first source that is a picture wins, and what is not one is passed over
    asked = []

    def download(url):
        asked.append(url)
        if "broken" in url:
            raise OSError("HTTP Error 403: Forbidden")
        return b"<html>not a picture</html>" if "page" in url else photo

    monkeypatch.setattr(storyboards, "_download", download)
    sources = ["https://example.com/broken.jpg", "https://example.com/page", "https://example.com/full.png", "https://example.com/never"]
    status, again = client.post("/api/storyboard/import", {"slug": slug, "scene": scene, "sources": sources})
    assert status == 200 and asked == sources[:3]
    assert again["name"] == data["name"] and again["storyboard"]["scenes"][0]["images"] == [data["name"]]
    # nothing usable: said so, nothing added
    status, err = client.post("/api/storyboard/import", {"slug": slug, "scene": scene, "sources": ["https://example.com/broken.jpg", "data:text/html;base64,PGI+"]})
    assert status == 400 and "403" in err["errors"][0]
    for bad in ([], "https://example.com/a.png", [5], ["https://example.com/a.png"] * 7):
        assert client.post("/api/storyboard/import", {"slug": slug, "scene": scene, "sources": bad})[0] == 400
    assert client.post("/api/storyboard/import", {"slug": slug, "scene": "nosuch", "sources": [_data_url(media["photo"])]})[0] == 400
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["scenes"][0]["images"] == [data["name"]]


def test_import_turns_unusual_formats_into_png(client, tmp_path):
    from PIL import Image

    slug, _ = _new(client)
    Image.new("RGB", (40, 30), "red").save(tmp_path / "a.tiff")
    status, data = client.post("/api/storyboard/import", {"slug": slug, "scene": "refs", "sources": [_data_url(tmp_path / "a.tiff", "image/tiff")]})
    assert status == 200 and data["name"].endswith(".png")
    assert client.get(f"/api/storyboard/image?slug={slug}&name={data['name']}")[1][:4] == b"\x89PNG"


@pytest.mark.parametrize("url", ["http://127.0.0.1:8766/api/settings", "http://localhost/x.png", "http://192.168.1.1/x.png",
                                 "http://[::1]/x.png", "file:///etc/passwd", "ftp://example.com/x.png", "https:///x.png"])
def test_import_never_fetches_from_this_machine_or_the_home_network(url):
    with pytest.raises(storyboards.WorkspaceError):
        storyboards._check_public(url)


def test_a_big_drop_fits_but_other_routes_keep_their_limit(client, media):
    slug, board = _new(client)
    big = _data_url(media["photo"]) + "A" * (2 << 20)  # trailing base64 padding the decoder ignores: a 2 MB request
    assert client.post("/api/storyboard/import", {"slug": slug, "scene": "refs", "sources": [big]})[0] == 200
    from reelcut.studio import app, routes

    assert routes.BODY_LIMIT == {"/api/storyboard/import": 40 << 20} and app.MAX_BODY == 1 << 20  # the one exception


def test_style_skills_are_ticked_named_and_turned_on(client, studio, tmp_path):
    from reelcut.studio import skills

    agents = tmp_path / "agents-home"
    (agents / ".claude").mkdir(parents=True)  # Claude is set up here, Codex is not
    _, data = client.get("/api/storyboard/skills")
    names = [s["name"] for s in data["skills"]]
    assert {"faceless-shorts-script", "style-2d-in-3d-world", "style-8bit-pixel", "style-full-3d"} <= set(names)
    assert all(s["prompt"] and s["label"] and s["enabled"] == [] for s in data["skills"])
    assert [s["group"] for s in data["skills"]][0] == "Story"
    slug = client.post("/api/storyboard/new", {"title": "Clock"})[1]["slug"]
    board = client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]
    assert board["skills"] == []
    status, saved = client.post("/api/storyboard/save", {"slug": slug, "title": "Clock", "scenes": board["scenes"],
                                                         "skills": ["style-8bit-pixel", "style-8bit-pixel"]})
    assert status == 200 and saved["storyboard"]["skills"] == ["style-8bit-pixel"]
    link = agents / ".claude/skills/style-8bit-pixel"
    assert link.is_symlink() and (link / "SKILL.md").is_file() and not (agents / ".codex").exists()
    assert skills.enabled("style-8bit-pixel") == ["claude"]
    # A save that says nothing about skills keeps them; an unknown one is refused.
    client.post("/api/storyboard/save", {"slug": slug, "title": "Clock", "scenes": board["scenes"]})
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["skills"] == ["style-8bit-pixel"]
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Clock", "scenes": board["scenes"], "skills": ["nope"]})[0] == 400


def test_a_skill_the_user_already_has_is_left_alone(studio, tmp_path):
    from reelcut.studio import skills

    mine = tmp_path / "agents-home/.claude/skills/style-full-3d"
    mine.mkdir(parents=True)
    (mine / "SKILL.md").write_text("my own")
    skills.seed(studio)
    assert skills.enable(studio, "style-full-3d") == ["claude"]
    assert not mine.is_symlink() and (mine / "SKILL.md").read_text() == "my own"
    # One the user drops into the workspace shows up, described by its front matter.
    extra = studio / "skills/my-look"
    extra.mkdir()
    (extra / "SKILL.md").write_text("---\nname: my-look\ndescription: Grainy film look.\n---\nbody")
    found = {s["name"]: s for s in skills.catalogue(studio)}["my-look"]
    assert found["prompt"] == "Grainy film look." and found["group"] == "Other" and found["label"] == "My look"


def test_workflow_cards_are_style_skills_too(client):
    from reelcut.studio import api_workflows

    _, data = client.get("/api/storyboard/skills")
    by_name = {s["name"]: s for s in data["skills"]}
    assert by_name["underdog-skit-edit"]["group"] == "Story" and by_name["underdog-skit-edit"]["workflow"] is None
    cards = api_workflows.cards()
    stand_ins = {s["workflow"]["id"]: s for s in data["skills"] if s["workflow"]}
    assert set(stand_ins) == set(cards)  # every card of the Workflows page can be ticked on a storyboard
    for card_id, skill in stand_ins.items():
        w = skill["workflow"]
        assert skill["group"] == "Production" and cards[card_id].field(w["field"]).kind in ("text", "textarea")
        # The copy is the card's own prompt with the storyboard as its story.
        status, out = client.post("/api/workflows/render", {"id": card_id, "values": {**w["values"], w["field"]: "STORYBOARD TEXT"}})
        assert status == 200 and "STORYBOARD TEXT" in out["prompt"]
        assert out["prompt"] == api_workflows.fill(cards[card_id], {**w["values"], w["field"]: "STORYBOARD TEXT"})


def test_a_malformed_workflow_entry_is_an_ordinary_skill(studio):
    from reelcut.studio import skills

    d = studio / "skills/odd"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: odd\ndescription: Odd.\n---\n")
    (d / "reelstudio.json").write_text('{"workflow": "viral"}')
    assert {s["name"]: s for s in skills.catalogue(studio)}["odd"]["workflow"] is None


def test_music_trim_and_waveform(client, studio, songs):
    slug, _ = _new(client)
    assert client.post("/api/storyboard/music/trim", {"slug": slug, "start": 1})[0] == 400  # no music yet
    music = client.post("/api/storyboard/music", {"slug": slug, "source": "videos", "rel": "songs/old.m4a"})[1]["storyboard"]["music"]
    assert music["start"] == 0 and music["end"] is None
    status, data = client.post("/api/storyboard/music/trim", {"slug": slug, "start": 17.512, "end": 48})
    assert status == 200 and (data["storyboard"]["music"]["start"], data["storyboard"]["music"]["end"]) == (17.51, 48.0)
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["music"]["start"] == 17.51
    # saving the scenes keeps the trim
    board = client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]
    saved = client.post("/api/storyboard/save", {"slug": slug, "title": board["title"], "scenes": board["scenes"]})[1]["storyboard"]
    assert saved["music"]["end"] == 48.0
    for bad in ({"start": -1}, {"start": 5, "end": 5.5}, {"start": "3"}, {"start": True}):
        assert client.post("/api/storyboard/music/trim", {"slug": slug, **bad})[0] == 400
    assert client.post("/api/storyboard/music/trim", {"slug": slug, "start": 3})[1]["storyboard"]["music"] == {**music, "start": 3.0, "end": None}
    status, wave = client.get(f"/api/storyboard/music/peaks?slug={slug}")
    assert status == 200 and wave["rate"] == 50 and isinstance(wave["peaks"], list) and wave["duration"] == round(len(wave["peaks"]) / 50, 2)
    # a new track starts whole again
    again = client.post("/api/storyboard/music", {"slug": slug, "source": "downloads", "rel": "new.m4a"})[1]["storyboard"]["music"]
    assert again["start"] == 0 and again["end"] is None


# ---- reference reel and the trending formats ----

REF = {"url": "https://media.makeviral.ai/templates/x/original.mp4", "title": "Ibiza Final Boss", "by": "someone",
       "poster": "https://media.makeviral.ai/templates/x/poster.jpg", "page": "https://www.makeviral.ai/templates/x", "original": ""}


def test_reference_reel_is_saved_with_the_setup(client):
    slug, board = _new(client)
    assert board["setup"]["reference"] is None
    scenes = [_scene("a", "hi")]
    setup = {**storyboards.empty_setup(), "reference": {"url": "https://www.instagram.com/reel/abc/"}}
    status, data = client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "setup": setup})
    assert status == 200
    assert data["storyboard"]["setup"]["reference"] == {"url": "https://www.instagram.com/reel/abc/", "title": "", "by": "", "poster": "", "page": "", "original": ""}
    setup["reference"] = REF
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "setup": setup})[0] == 200
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["setup"]["reference"] == REF
    # a save without the setup keeps it; null takes it off
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes})[1]["storyboard"]["setup"]["reference"] == REF
    setup["reference"] = None
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "setup": setup})[1]["storyboard"]["setup"]["reference"] is None


@pytest.mark.parametrize("bad", ["https://a.example/x", {}, {"url": "javascript:alert(1)"}, {"url": "file:///etc/passwd"},
                                 {"url": "https://a.example/x y"}, {"url": "https://a.example/x", "poster": "data:image/png;base64,AAAA"},
                                 {"url": "https://a.example/x", "title": 5}, {"url": "https://" + "a" * 2100}])
def test_reference_reel_refusals(client, bad):
    slug, _ = _new(client)
    setup = {**storyboards.empty_setup(), "reference": bad}
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": [_scene("a", "hi")], "setup": setup})[0] == 400


def test_board_from_before_the_reference_reel_still_loads(client, studio):
    slug, _ = _new(client)
    file = studio / "storyboards" / slug / "board.json"
    data = json.loads(file.read_text())
    del data["setup"]["reference"]
    file.write_text(json.dumps(data))
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["setup"]["reference"] is None


def _templates(n=2):
    return json.dumps({"templates": [
        {"slug": f"t{i}", "name": f"Trend {i}", "summary": "s", "rank": i + 1, "pageUrl": f"https://www.makeviral.ai/templates/t{i}",
         "example": {"video": f"https://media.makeviral.ai/t{i}.mp4", "poster": f"https://media.makeviral.ai/t{i}.jpg", "seconds": 7.34,
                     "originalReel": {"creator": "who", "url": "https://www.tiktok.com/@who/video/1"}}} for i in range(n)]
        + [{"slug": "novideo", "name": "No video", "example": {}}, {"slug": "bad", "name": "Bad", "example": {"video": "javascript:x"}}, "junk"]}).encode()


def test_trends_reads_caches_and_survives_an_outage(monkeypatch):
    from reelcut.studio import makeviral

    monkeypatch.setattr(makeviral, "_cache", {})
    calls = []

    def ok(url, timeout):
        calls.append(url)
        return 200, {}, _templates()

    got = makeviral.trends("  Final   boss ", 2, ok)
    assert [t["slug"] for t in got["trends"]] == ["t0", "t1"] and got["more"] is False and "error" not in got
    assert got["trends"][0] == {"slug": "t0", "name": "Trend 0", "summary": "s", "rank": 1, "video": "https://media.makeviral.ai/t0.mp4",
                                "poster": "https://media.makeviral.ai/t0.jpg", "seconds": 7.3, "page": "https://www.makeviral.ai/templates/t0",
                                "creator": "who", "original": "https://www.tiktok.com/@who/video/1"}
    assert "query=Final+boss" in calls[0] and "limit=50" in calls[0] and "output=video" in calls[0]
    makeviral.trends("final boss", 2, ok)  # the same question: answered from the cache
    one = makeviral.trends("Final Boss", 1, ok)  # a shorter or longer list is a slice of the same answer
    assert len(calls) == 1 and [t["slug"] for t in one["trends"]] == ["t0"] and one["more"] is True

    def down(url, timeout):
        raise makeviral.MakeViralError("MakeViral can't be reached: no network")

    assert makeviral.trends("other", 20, down) == {"trends": [], "more": False, "error": "MakeViral can't be reached: no network", "stale": False}
    monkeypatch.setattr(makeviral, "TTL_S", 0.0)  # the cached answer is old now
    stale = makeviral.trends("final boss", 2, down)
    assert stale["stale"] is True and len(stale["trends"]) == 2 and stale["error"]
    busy = makeviral.trends("x", 500, lambda u, t: (429, {"retry-after": "30"}, b""))
    assert "30 s" in busy["error"] and busy["trends"] == []
    assert makeviral.trends("z", 5, lambda u, t: (200, {}, b"<html>"))["error"].startswith("MakeViral's answer could not be read")
    assert makeviral.trends("w", 5, lambda u, t: (503, {}, b""))["error"] == "MakeViral answered 503"


def test_trends_route_answers_even_when_makeviral_is_down(client, monkeypatch):
    from reelcut.studio import makeviral

    monkeypatch.setattr(makeviral, "_cache", {})
    monkeypatch.setattr(makeviral, "urlopen_transport", lambda url, timeout: (200, {}, _templates(1)))
    status, data = client.get("/api/storyboard/trends?query=boss&limit=1")
    assert status == 200 and data["ok"] and [t["slug"] for t in data["trends"]] == ["t0"]

    def down(url, timeout):
        raise makeviral.MakeViralError("MakeViral can't be reached: no network")

    monkeypatch.setattr(makeviral, "urlopen_transport", down)
    status, data = client.get("/api/storyboard/trends?query=nothing")
    assert status == 200 and data["ok"] and data["trends"] == [] and "can't be reached" in data["error"]


# ---- creators: a saved list, and each one's reels through Instagram's Business Discovery ----

@pytest.fixture
def lookup(tmp_path, monkeypatch):
    """Creator lookup set up with a made-up token, and Instagram answered by the test."""
    from reelcut.studio import creators

    file = tmp_path / "instagram-discovery.json"
    file.write_text(json.dumps({"token": "EAASECRET", "accounts": [{"id": "1784", "username": "me"}]}))
    monkeypatch.setattr(creators, "ACCOUNT", file)
    monkeypatch.setattr(creators, "_cache", {})
    return creators


def _discovery(n=3, after="NEXT"):
    media = [{"id": str(i), "media_type": "VIDEO", "media_product_type": "REELS", "permalink": f"https://www.instagram.com/reel/r{i}/",
              "like_count": 10 * i, "comments_count": i, "view_count": 1000 * i, "thumbnail_url": f"https://scontent.cdninstagram.com/t{i}.jpg",
              "timestamp": "2026-12-01T10:00:00+0000", "caption": f"Reel {i}\nmore", **({"media_url": f"https://scontent.cdninstagram.com/v{i}.mp4"} if i % 2 else {})}
             for i in range(1, n + 1)]
    media.append({"id": "photo", "media_type": "IMAGE", "media_product_type": "FEED", "permalink": "https://www.instagram.com/p/x/"})
    media += [{"id": f"pad{i}", "media_type": "IMAGE", "media_product_type": "FEED", "permalink": "https://www.instagram.com/p/y/"} for i in range(24)]
    return json.dumps({"business_discovery": {"username": "Dog.Chef", "name": "Dog Chef", "followers_count": 1234,
                                              "media": {"data": media, "paging": {"cursors": {"after": after}}}}, "id": "1784"}).encode()


def test_creator_names_as_people_type_them(lookup):
    assert [lookup.clean(n) for n in ("@Dog.Chef", " dog.chef ", "https://www.instagram.com/Dog.Chef/?hl=en", "instagram.com/dog.chef")] == ["dog.chef"] * 4
    for bad in ("", "two words", "a/b", "x" * 31, "https://www.instagram.com/reel/abc/", "näme"):
        with pytest.raises(ValueError):
            lookup.clean(bad)


def test_creator_reels_reads_caches_pages_and_hides_the_token(lookup):
    calls = []

    def ok(url, timeout):
        calls.append(url)
        return 200, _discovery()

    got = lookup.reels("@Dog.Chef", send=ok)
    assert got["connected"] and got["creator"] == {"username": "Dog.Chef", "name": "Dog Chef", "followers": 1234} and got["after"] == "NEXT"
    assert [r["id"] for r in got["reels"]] == ["1", "2", "3"]  # the photos are left out
    assert got["reels"][0] == {"id": "1", "url": "https://www.instagram.com/reel/r1/", "video": "https://scontent.cdninstagram.com/v1.mp4",
                               "poster": "https://scontent.cdninstagram.com/t1.jpg", "caption": "Reel 1\nmore", "views": 1000, "likes": 10,
                               "comments": 1, "posted": "2026-12-01T10:00:00+0000"}
    assert got["reels"][1]["video"] == ""  # Instagram gave no video address for this one
    assert "username%28dog.chef%29" in calls[0] and "/1784?" in calls[0] and "EAASECRET" not in json.dumps(got)
    lookup.reels("dog.chef", send=ok)
    assert len(calls) == 1  # reused
    lookup.reels("dog.chef", fresh=True, send=ok)
    lookup.reels("dog.chef", "NEXT", send=ok)
    assert len(calls) == 3 and ".after%28NEXT%29" in calls[2]
    with pytest.raises(ValueError):
        lookup.reels("dog.chef", "bad cursor)", send=ok)

    def down(url, timeout):
        raise lookup.CreatorsError("Instagram can't be reached: no network")

    stale = lookup.reels("dog.chef", fresh=True, send=down)
    assert stale["stale"] is True and len(stale["reels"]) == 3 and "can't be reached" in stale["error"]
    err = lambda body, status=400: lookup.reels("other", fresh=True, send=lambda u, t: (status, json.dumps(body).encode()))["error"]  # noqa: E731
    assert "no such account, or it is a personal one" in err({"error": {"code": 110, "error_subcode": 2207013, "message": "Invalid user id"}})
    assert "asking for a pause" in err({"error": {"code": 4, "message": "Application request limit reached"}})
    assert "expired" in err({"error": {"code": 190, "message": "Error validating access token EAASECRET"}})
    assert "EAASECRET" not in err({"error": {"code": 1, "message": "bad token EAASECRET here"}})
    assert "isn't JSON" in lookup.reels("other", fresh=True, send=lambda u, t: (502, b"<html>"))["error"]


def test_creators_routes_keep_a_list_and_need_the_lookup(client, studio, lookup, monkeypatch):
    monkeypatch.setattr(lookup, "urlopen_transport", lambda url, timeout: (200, _discovery(2, "")))
    assert client.get("/api/storyboard/creators")[1] | {"ok": True} == {"ok": True, "connected": True, "account": "me", "creators": []}
    status, data = client.post("/api/storyboard/creators", {"username": "@Dog.Chef"})
    assert status == 200 and data["creators"] == ["dog.chef"]
    assert client.post("/api/storyboard/creators", {"username": "dog.chef"})[1]["creators"] == ["dog.chef"]  # once
    assert json.loads((studio / "creators.json").read_text()) == {"creators": ["dog.chef"]}
    status, data = client.get("/api/storyboard/creator?username=dog.chef")
    assert status == 200 and [r["id"] for r in data["reels"]] == ["1", "2"] and data["after"] == "" and "EAASECRET" not in json.dumps(data)
    assert client.get("/api/storyboard/creator?username=bad%20name")[0] == 400
    # an account Instagram can't read is not added
    monkeypatch.setattr(lookup, "urlopen_transport", lambda url, timeout: (400, json.dumps({"error": {"code": 110, "error_subcode": 2207013}}).encode()))
    status, data = client.post("/api/storyboard/creators", {"username": "nobody"})
    assert status == 400 and "no such account" in data["errors"][0]
    assert client.post("/api/storyboard/creators", {"username": "dog.chef", "remove": True})[1]["creators"] == []
    # without the lookup file: the page is told, nothing is asked of Instagram, nobody is added
    monkeypatch.setattr(lookup, "ACCOUNT", studio / "missing.json")
    assert client.get("/api/storyboard/creators")[1]["connected"] is False
    assert client.get("/api/storyboard/creator?username=dog.chef")[1] | {"ok": True} == {"ok": True, "connected": False, "creator": {"username": "dog.chef", "name": "", "followers": None}, "reels": [], "after": ""}
    assert client.post("/api/storyboard/creators", {"username": "dog.chef"})[0] == 400


def test_remix_page_is_saved_with_its_photos(client, studio, home):
    slug, board = _new(client)
    assert board["remix"] == storyboards.empty_remix() == {"mode": "motion", "resolution": "720p", "finish": "smooth", **{k: "" for k in storyboards.REMIX_FIELDS}, "images": []}
    for size in storyboards.SIZES:  # every size, on the remix and on the setup
        saved = client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": board["scenes"], "remix": {**board["remix"], "resolution": size},
                                                      "setup": {**board["setup"], "resolution": size}})[1]["storyboard"]
        assert saved["remix"]["resolution"] == saved["setup"]["resolution"] == size
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": board["scenes"], "setup": {**board["setup"], "resolution": "8k"}})[0] == 400
    scenes = board["scenes"]
    face = client.post("/api/storyboard/attach", {"slug": slug, "scene": "remix", "source": "pictures", "rel": "new.png"})[1]["name"]
    remix = {**storyboards.empty_remix(), "mode": "swap", "resolution": "480p", "finish": "upscale", "who": "The dancer becomes Rex.", "lighting": "Golden hour.", "images": [face]}
    status, data = client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "remix": remix})
    assert status == 200 and data["storyboard"]["remix"] == remix
    assert client.get("/api/storyboards")[1]["storyboards"][0]["image"] == face
    # a save without a remix (an older caller, or an agent changing the scenes) keeps it and its photo
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes})[1]["storyboard"]["remix"] == remix
    assert [p.name for p in (studio / "storyboards" / slug / "images").iterdir()] == [face]
    # refused: an unknown mode or size, text that is not text, a photo that is not the storyboard's, and its id as a scene's
    for bad in ({**remix, "mode": "magic"}, {**remix, "resolution": "8k"}, {**remix, "finish": "magic"}, {**remix, "voice": 5}, {**remix, "images": ["0123456789abcdef.png"]}, "nope"):
        assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "remix": bad})[0] == 400
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": [{"id": "remix", "text": ""}]})[0] == 400
    assert client.get(f"/api/storyboard?slug={slug}")[1]["storyboard"]["remix"] == remix
    # taking the photo off drops its copy
    assert client.post("/api/storyboard/save", {"slug": slug, "title": "Dog ad", "scenes": scenes, "remix": {**remix, "images": []}})[0] == 200
    assert not list((studio / "storyboards" / slug / "images").iterdir())


def test_storyboard_from_before_the_remix_still_opens(client, studio):
    (studio / "storyboards/old").mkdir(parents=True)
    (studio / "storyboards/old/board.json").write_text(json.dumps({"title": "Old", "scenes": [], "remix": {"mode": "gone", "images": "x"}}))
    assert client.get("/api/storyboard?slug=old")[1]["storyboard"]["remix"] == storyboards.empty_remix()
