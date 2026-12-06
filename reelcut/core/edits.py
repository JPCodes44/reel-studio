"""Changes to a project as small commands that know how to undo themselves.

Four primitives cover every edit: SetProps, Insert, Remove and Move, plus Batch
to group them into one undo step. apply() changes the project in place and
returns the exact command that undoes it, so undo of an undo is a redo.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

from .model import Clip, Effect, Project, Text, Track, ValidationError, convert, field_type, to_dict

SINGLETONS = ("captions", "music", "look", "post")
PROJECT_FIELDS = {"fps"}
READONLY = {"id", "items"}


class EditError(ValueError):
    pass


def collection(project: Project, name: str) -> tuple[list, type]:
    if name == "tracks":
        return project.tracks, Track
    if name == "texts":
        return project.texts, Text
    if name == "effects":
        return project.effects, Effect
    if isinstance(name, str) and name.startswith("track:"):
        track_id = name[len("track:"):]
        for track in project.tracks:
            if track.id == track_id:
                return track.items, Clip
        raise EditError(f"there is no track {track_id}")
    raise EditError(f"unknown collection {name!r}")


def locate(project: Project, item_id: str) -> tuple[str, list, int]:
    """(collection name, the list, index) of the item with this id."""
    for i, track in enumerate(project.tracks):
        if track.id == item_id:
            return "tracks", project.tracks, i
        for j, clip in enumerate(track.items):
            if clip.id == item_id:
                return f"track:{track.id}", track.items, j
    for name in ("texts", "effects"):
        items = getattr(project, name)
        for i, item in enumerate(items):
            if item.id == item_id:
                return name, items, i
    raise EditError(f"nothing has the id {item_id!r}")


def target(project: Project, item_id: str):
    if item_id == "project":
        return project
    if item_id in SINGLETONS:
        return getattr(project, item_id)
    _, items, i = locate(project, item_id)
    return items[i]


class Command:
    def apply(self, project: Project) -> "Command":
        raise NotImplementedError

    def touched(self) -> set[str]:
        raise NotImplementedError

    def to_dict(self) -> dict:
        raise NotImplementedError


@dataclass
class SetProps(Command):
    id: str
    props: dict

    def apply(self, project: Project) -> Command:
        obj = target(project, self.id)
        names = {f.name for f in fields(obj)}
        staged, old = {}, {}
        for key, value in self.props.items():
            name = "in_" if key == "in" else key
            # "in_" is the attribute name; the JSON name "in" is the only accepted spelling.
            editable = (key != "in_" and name in names and name not in READONLY
                        and (obj is not project or name in PROJECT_FIELDS))
            if not editable:
                raise EditError(f"{self.id} has no editable field {key!r}")
            staged[name] = convert(field_type(type(obj), name), value, f"{self.id}.{key}")
            old[key] = to_dict(getattr(obj, name))
        for name, value in staged.items():
            setattr(obj, name, value)
        return SetProps(self.id, old)

    def touched(self) -> set[str]:
        return {self.id}

    def to_dict(self) -> dict:
        return {"op": "set", "id": self.id, "props": self.props}


@dataclass
class Insert(Command):
    collection: str
    index: int
    item: dict

    def apply(self, project: Project) -> Command:
        items, cls = collection(project, self.collection)
        if not 0 <= self.index <= len(items):
            raise EditError(f"index {self.index} is outside {self.collection} (0..{len(items)})")
        obj = convert(cls, self.item, self.collection)
        items.insert(self.index, obj)
        return Remove(obj.id)

    def touched(self) -> set[str]:
        return {self.collection} | ({self.item["id"]} if "id" in self.item else set())

    def to_dict(self) -> dict:
        return {"op": "insert", "collection": self.collection, "index": self.index, "item": self.item}


@dataclass
class Remove(Command):
    id: str

    def apply(self, project: Project) -> Command:
        if self.id == project.tracks[0].id:
            raise EditError("the main track can't be removed")
        name, items, i = locate(project, self.id)
        obj = items.pop(i)
        return Insert(name, i, to_dict(obj))

    def touched(self) -> set[str]:
        return {self.id}

    def to_dict(self) -> dict:
        return {"op": "remove", "id": self.id}


@dataclass
class Move(Command):
    id: str
    collection: str
    index: int

    def apply(self, project: Project) -> Command:
        if self.id == project.tracks[0].id or (self.collection == "tracks" and self.index == 0):
            raise EditError("the main track stays first")
        name, items, i = locate(project, self.id)
        dest, cls = collection(project, self.collection)
        if not isinstance(items[i], cls):
            raise EditError(f"a {type(items[i]).__name__} can't go into {self.collection}")
        obj = items.pop(i)
        if not 0 <= self.index <= len(dest):
            items.insert(i, obj)
            raise EditError(f"index {self.index} is outside {self.collection} (0..{len(dest)})")
        dest.insert(self.index, obj)
        return Move(self.id, name, i)

    def touched(self) -> set[str]:
        return {self.id, self.collection}

    def to_dict(self) -> dict:
        return {"op": "move", "id": self.id, "collection": self.collection, "index": self.index}


@dataclass
class Batch(Command):
    commands: list[Command]

    def apply(self, project: Project) -> Command:
        done: list[Command] = []
        try:
            for command in self.commands:
                done.append(command.apply(project))
        except Exception:
            for inverse in reversed(done):
                inverse.apply(project)
            raise
        return Batch(list(reversed(done)))

    def touched(self) -> set[str]:
        out: set[str] = set()
        for command in self.commands:
            out |= command.touched()
        return out

    def to_dict(self) -> dict:
        return {"op": "batch", "commands": [c.to_dict() for c in self.commands]}


def command_from_dict(data: dict) -> Command:
    try:
        op = data["op"]
        if op == "set":
            return SetProps(str(data["id"]), dict(data["props"]))
        if op == "insert":
            return Insert(str(data["collection"]), int(data["index"]), dict(data["item"]))
        if op == "remove":
            return Remove(str(data["id"]))
        if op == "move":
            return Move(str(data["id"]), str(data["collection"]), int(data["index"]))
        if op == "batch":
            return Batch([command_from_dict(c) for c in data["commands"]])
    except (KeyError, TypeError, ValueError) as e:
        raise EditError(f"malformed command {data!r}: {e}") from None
    raise EditError(f"unknown op {data.get('op')!r}")


class History:
    """One project and its undo/redo stacks."""

    def __init__(self, project: Project, limit: int = 500):
        self.project = project
        self.limit = limit
        self._undo: list[Command] = []
        self._redo: list[Command] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def apply(self, command: Command) -> set[str]:
        inverse = command.apply(self.project)
        try:
            self.project.validate()
        except ValidationError:
            inverse.apply(self.project)
            raise
        self._undo.append(inverse)
        del self._undo[:-self.limit]
        self._redo.clear()
        return command.touched()

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._undo.pop().apply(self.project))
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._redo.pop().apply(self.project))
        return True
