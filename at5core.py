"""AT5 Tone Lab core: AmpliTube 5 preset model, catalogue, schema, lint, diff, index, store, CLI.

Standard library only. This module must never import tkinter."""
import argparse
import collections
import copy
import datetime
import difflib
import fnmatch
import hashlib
import json
import math
import os
import re
import sqlite3
import struct
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path

def app_dir():
    """Folder holding the config, the data and the databases: next to the .exe when frozen by
    PyInstaller, next to this file otherwise."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


HERE = app_dir()

EMPTY = "773b8ea7-b54a-4a3c-99df-ffbbf6d29271"
CUSTOM_IR = "10d30877-da5f-44c8-becb-c5476e9451a0"
TONEX = "25818891-3084-4feb-bd06-7a37d7221bcf"
TONEX_STOMP = "88477400-4035-411e-ac42-62d91f6bd233"
DEFAULT_SPEAKER = "942153d281fb4b089fc20e07a34e9ca7"
IR_SR, IR_SAMPLES = 44100, 2048
_JUCE_B64 = ".ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+"
_JUCE_IDX = {c: i for i, c in enumerate(_JUCE_B64)}
CUSTOM_IR_DEFAULTS = {
    "HighLevel": "0.77", "RoomType": "Hall", "RoomMicType": "Condenser 87",
    "Mic0Angle": "0", "Mic1Angle": "0", "Mic0XAxis": "0", "Mic1XAxis": "0",
    "Mic0YAxis": "0", "Mic1YAxis": "0", "Mic0Distance": "0", "Mic1Distance": "0",
    "Mic0Speaker": "0", "Mic1Speaker": "1", "GUILoadComplete": "0",
    "LowPass": "20000", "HiPass": "20", "Phase": "0", "CabSize": "0.5",
    "Tilt": "0.5", "Delay": "0", "Volume": "-20", "CustomIRCabID": "0",
}

SLOT_SECTIONS = ("StompA1", "StompA2", "StompStereo", "StompB1", "StompB2", "StompB3",
                 "LoopFxA", "LoopFxB", "LoopFxC", "RackA", "RackB", "RackC", "RackDI", "RackMaster")
AMP_SECTIONS = ("AmpA", "AmpB", "AmpC")
CAB_SECTIONS = ("CabA", "CabB", "CabC")
SPEAKER = re.compile(r"SpeakerModel\d")          # cab attributes, GUIDs stored without dashes


def gear_choice(name):
    """Kind of gear a cab parameter picks ('mic' or 'speaker'), None for any other parameter."""
    if name in ("Mic0Model", "Mic1Model"):
        return "mic"
    return "speaker" if SPEAKER.fullmatch(name) else None


def norm_guid(g):
    """GUIDs are compared lower-case and without dashes (speakers are stored without dashes)."""
    return (g or "").lower().replace("-", "")


def squash(s):
    """Lower-case alphanumerics only, so 'jcm800' matches the keywords 'JCM,800'."""
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def sha1(data):
    return hashlib.sha1(data).hexdigest()


# ----------------------------------------------------------------------------- config

class ConfigError(Exception):
    pass


@dataclass
class Config:
    presets_dir: Path
    user_dirs: list
    workspace_dirs: list
    gearinfo_dir: Path
    data_dir: Path
    index_db: Path
    journal_db: Path
    versions_dir: Path
    house_rules: bool = False

    @classmethod
    def load(cls, path=None):
        path = Path(path) if path else HERE / "tonelab_config.json"
        if not path.is_file():
            raise ConfigError(f"config file not found: {path}")
        raw = json.loads(path.read_text(encoding="utf-8"))
        base = path.resolve().parent

        def rel(value, root):
            q = Path(os.path.expandvars(os.path.expanduser(value)))
            return q.resolve() if q.is_absolute() else (root / q).resolve()

        presets = rel(raw["presets_dir"], base)
        cfg = cls(
            presets_dir=presets,
            user_dirs=[rel(v, presets) for v in raw.get("user_dirs", ["."])],
            workspace_dirs=[rel(v, base) for v in raw.get("workspace_dirs", [])],
            gearinfo_dir=rel(raw.get("gearinfo_dir", "gearinfo"), base),   # only to rebuild data\catalog.json
            data_dir=base / "data",
            index_db=base / "tonelab_index.sqlite",
            journal_db=base / "tonelab_journal.sqlite",
            versions_dir=base / "versions",
            house_rules=bool(raw.get("house_rules", False)),
        )
        if not cfg.presets_dir.is_dir():
            raise ConfigError(f"presets_dir does not exist: {cfg.presets_dir}")
        return cfg

    def source_of(self, path):
        """'mine' (editable), 'workspace' (indexed extra folder) or 'factory' (read-only)."""
        return self.source_of_folder(Path(path).resolve().parent)

    def source_of_folder(self, folder):
        """Source of the presets that sit directly in an already resolved folder."""
        root = self.presets_dir.resolve()
        for d in self.user_dirs:
            d = Path(d).resolve()
            if d == root:
                if folder == root:               # the root itself is not recursive
                    return "mine"
            elif d == folder or d in folder.parents:
                return "mine"
        for d in self.workspace_dirs:
            if folder == Path(d).resolve():
                return "workspace"
        return "factory"


def iter_preset_files(cfg):
    """Yield (path, source) for every .at5p of the library, then of the workspace folders."""
    folders, seen = {}, set()

    def folder_info(folder):
        """(resolved folder, source), worked out once per folder rather than several times per file."""
        if folder not in folders:
            real = folder.resolve()
            folders[folder] = (real, cfg.source_of_folder(real))
        return folders[folder]

    for p in sorted(cfg.presets_dir.rglob("*.at5p")):
        real, source = folder_info(p.parent)
        seen.add(real / p.name)
        yield p, source
    for d in cfg.workspace_dirs:
        for p in sorted(Path(d).glob("*.at5p")):
            real, _source = folder_info(p.parent)
            if real / p.name not in seen:
                yield p, "workspace"


# ----------------------------------------------------------------------------- catalogue

@dataclass(frozen=True)
class Gear:
    guid: str
    kind: str        # amp | cab | fx | mic | speaker
    name: str
    short: str
    keywords: str


class Catalog:
    SOURCES = (("Amps", "amp"), ("Cabs", "cab"), ("Stomps", "fx"), ("Racks", "fx"),
               ("Mics", "mic"), ("RoomMics", "mic"), ("Speakers", "speaker"))

    def __init__(self, gears):
        self.by_guid = {norm_guid(g.guid): g for g in gears}

    @classmethod
    def build(cls, gearinfo_dir):
        gears = []
        for stem, kind in cls.SOURCES:
            data = json.loads((Path(gearinfo_dir) / f"{stem}.json").read_text(encoding="utf-8"))
            for m in data["Models"]:
                if m.get("Guid"):
                    gears.append(Gear(m["Guid"], kind, m["Name"], m.get("ShortName", ""), m.get("Keywords", "")))
        return cls(gears)

    @classmethod
    def for_config(cls, cfg, rebuild=False):
        path = cfg.data_dir / "catalog.json"
        if path.is_file() and not rebuild:
            return cls([Gear(**g) for g in json.loads(path.read_text(encoding="utf-8"))])
        if not cfg.gearinfo_dir.is_dir():
            raise ConfigError(f"{path} is missing and gearinfo_dir does not exist to rebuild it: {cfg.gearinfo_dir}")
        cat = cls.build(cfg.gearinfo_dir)
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([asdict(g) for g in cat.by_guid.values()], indent=1), encoding="utf-8")
        return cat

    def get(self, guid):
        return self.by_guid.get(norm_guid(guid))

    def name(self, guid):
        g = self.get(guid)
        return g.name if g else f"Unknown {norm_guid(guid)[:8]}"

    def find(self, kind, text):
        """Normalised GUIDs of the gear of this kind whose name, short name or keywords contain text."""
        needle = squash(text)
        return {k for k, g in self.by_guid.items()
                if g.kind == kind and needle in squash(f"{g.name} {g.short} {g.keywords}")}


# ----------------------------------------------------------------------------- preset

class PresetError(Exception):
    pass


@dataclass
class Slot:
    section: str
    index: int
    guid: str
    el: ET.Element

    @property
    def empty(self):
        return norm_guid(self.guid) in ("", norm_guid(EMPTY))

    @property
    def params(self):
        return self.el.attrib

    @property
    def bypassed(self):
        return self.el.get("Bypass") == "1"


ACTIVE_PATHS = {"Chain11": "A", "Chain11Split": "A", "Chain12": "AB", "Chain13": "ABC"}


def fmt_value(v):
    """Format a value the way presets store it (same %.6g as at5edit.fmt)."""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, str):
        return v
    if isinstance(v, int):
        return str(v)
    if not math.isfinite(v):
        raise ValueError(f"not a finite number: {v}")
    return f"{float(v):.6g}"


# ----------------------------------------------------------------------------- custom IR audio

def juce_encode(data):
    """Encode bytes with JUCE MemoryBlock::toBase64Encoding ('<size>.' + LSB-first 6-bit stream)."""
    out, n = [], len(data)
    for i in range(0, n, 3):
        chunk = data[i:i + 3]
        v = int.from_bytes(chunk, "little")
        for j in range((len(chunk) * 8 + 5) // 6):
            out.append(_JUCE_B64[(v >> (6 * j)) & 63])
    return f"{n}." + "".join(out)


def juce_decode(blob):
    """Decode a JUCE MemoryBlock base64 string back into raw bytes."""
    try:
        size_s, payload = blob.split(".", 1)
        size = int(size_s)
        out = bytearray()
        for i in range(0, len(payload), 4):
            v = 0
            for j, c in enumerate(payload[i:i + 4]):
                v |= _JUCE_IDX[c] << (6 * j)
            out.extend(v.to_bytes(3, "little")[:min(3, size - len(out))])
    except (ValueError, KeyError) as e:
        raise PresetError(f"invalid Custom IR blob: {e}") from e
    if len(out) != size:
        raise PresetError(f"Custom IR blob truncated: got {len(out)} bytes, expected {size}")
    return bytes(out)


def ir_to_blob(samples):
    """Pack up to 2048 mono float samples at 44.1 kHz into an AmpliTube CustomIRBuffer string."""
    s = [float(x) for x in samples[:IR_SAMPLES]]
    if len(s) < IR_SAMPLES:
        s.extend([0.0] * (IR_SAMPLES - len(s)))
    return juce_encode(struct.pack(f"<2f{IR_SAMPLES}f", float(IR_SR), float(IR_SAMPLES), *s))


def blob_to_ir(blob):
    """Unpack an AmpliTube CustomIRBuffer string into (sample_rate, [samples])."""
    raw = juce_decode(blob)
    if len(raw) < 8:
        raise PresetError("Custom IR blob has no header")
    sr, count = struct.unpack_from("<2f", raw, 0)
    n = min(int(count), (len(raw) - 8) // 4)
    return int(sr), list(struct.unpack_from(f"<{n}f", raw, 8))


def _resample_ir(samples, src_sr, dst_sr=IR_SR, count=IR_SAMPLES):
    if src_sr == dst_sr:
        return list(samples[:count])
    ratio = src_sr / dst_sr
    cutoff = min(1.0, dst_sr / src_sr)
    taps = 16
    out, n_in = [], len(samples)
    for k in range(count):
        center = k * ratio
        base = int(math.floor(center))
        if base - taps >= n_in:
            out.append(0.0)
            continue
        acc = wsum = 0.0
        for m in range(base - taps + 1, base + taps + 1):
            d = center - m
            u = d / taps
            if abs(u) >= 1.0:
                continue
            win = 0.42 + 0.5 * math.cos(math.pi * u) + 0.08 * math.cos(2.0 * math.pi * u)
            x = d * cutoff
            sinc = cutoff if abs(x) < 1e-9 else math.sin(math.pi * x) / (math.pi * d)
            w = win * sinc
            wsum += w
            if 0 <= m < n_in:
                acc += samples[m] * w
        out.append(acc / wsum if wsum else 0.0)
    return out


def read_wav_ir(path):
    """Read a PCM (8/16/24/32-bit) or IEEE-float (32/64-bit) WAV file into (left_2048, right_2048) at 44.1 kHz."""
    raw = Path(path).read_bytes()
    if len(raw) < 44 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise PresetError(f"{Path(path).name} is not a RIFF WAVE file")
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(raw):
        cid, csize = raw[pos:pos + 4], struct.unpack_from("<I", raw, pos + 4)[0]
        body = raw[pos + 8:pos + 8 + csize]
        if cid == b"fmt " and len(body) >= 16:
            tag, ch, sr, _br, align, bits = struct.unpack_from("<HHIIHH", body, 0)
            if tag == 0xFFFE and len(body) >= 26:
                tag = struct.unpack_from("<H", body, 24)[0]
            fmt = (tag, ch, sr, align, bits)
        elif cid == b"data":
            data = body
            if fmt is not None:
                break
        pos += 8 + csize + (csize & 1)
    if fmt is None or data is None:
        raise PresetError(f"{Path(path).name} is missing WAV fmt or data chunk")
    tag, ch, sr, align, bits = fmt
    if ch < 1 or sr <= 0 or align < 1:
        raise PresetError(f"{Path(path).name} has invalid WAV header")
    needed = min(len(data) // align, int(math.ceil(IR_SAMPLES * sr / IR_SR)) + 32)
    bps = bits // 8
    left, right = [], []

    def sample_at(offset):
        if tag == 1 and bits == 8:
            return (data[offset] - 128) / 128.0
        if tag == 1 and bits == 16:
            return struct.unpack_from("<h", data, offset)[0] / 32768.0
        if tag == 1 and bits == 24:
            return int.from_bytes(data[offset:offset + 3], "little", signed=True) / 8388608.0
        if tag == 1 and bits == 32:
            return struct.unpack_from("<i", data, offset)[0] / 2147483648.0
        if tag == 3 and bits == 32:
            return struct.unpack_from("<f", data, offset)[0]
        if tag == 3 and bits == 64:
            return struct.unpack_from("<d", data, offset)[0]
        raise PresetError(f"unsupported WAV format (tag={tag}, {bits}-bit)")

    last_off = (ch - 1) * bps
    for f in range(needed):
        base = f * align
        s0 = sample_at(base)
        left.append(s0)
        right.append(s0 if ch == 1 else sample_at(base + last_off))
    if ch == 1:
        res = _resample_ir(left, sr)
        return res, list(res)
    return _resample_ir(left, sr), _resample_ir(right, sr)


def write_wav_ir(path, left, right=None):
    """Write 32-bit IEEE float WAV at 44.1 kHz (mono when left == right, stereo otherwise)."""
    right = left if right is None else right
    stereo = list(left) != list(right)
    ch = 2 if stereo else 1
    samples = [x for pair in zip(left, right) for x in pair] if stereo else list(left)
    pcm = struct.pack(f"<{len(samples)}f", *samples)
    fmt = struct.pack("<HHIIHH", 3, ch, IR_SR, IR_SR * ch * 4, ch * 4, 32)
    riff = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(pcm)) + pcm
    Path(path).write_bytes(b"RIFF" + struct.pack("<I", len(riff)) + riff)


class Preset:
    def __init__(self, root, path=None, raw=b""):
        self.root = root
        self.path = Path(path) if path else None
        self.raw = raw
        self.loaded_sha = sha1(raw) if raw else None
        self.newline = "\r\n" if b"\r\n" in raw else "\n"

    @classmethod
    def load(cls, path):
        return cls.from_bytes(Path(path).read_bytes(), path)

    @classmethod
    def from_bytes(cls, raw, path=None):
        try:
            root = ET.fromstring(raw.decode("utf-8", errors="replace").lstrip("\ufeff"))
        except ET.ParseError as e:
            raise PresetError(f"not valid XML: {e}") from e
        if root.tag != "Preset":
            raise PresetError(f"root element is <{root.tag}>, expected <Preset>")
        return cls(root, path, raw)

    # ---- identity
    @property
    def fmt(self):
        return self.root.get("Format", "")

    @property
    def version(self):
        return self.root.get("Version", "")

    @property
    def guid(self):
        return self.root.get("GUID", "")

    @property
    def editable(self):
        """AT4-format files stored with an .at5p extension are never modified."""
        return self.fmt == "at5p"

    @property
    def chain(self):
        el = self.root.find("Chain")
        return el.get("Preset", "") if el is not None else ""

    @property
    def name(self):
        return self.path.stem if self.path else ""

    # ---- reading
    def section(self, tag):
        el = self.root.find(tag)
        if el is None:
            raise KeyError(f"preset has no <{tag}> section")
        return el

    def slot_count(self, tag):
        return sum(1 for k in self.section(tag).attrib if re.fullmatch(r"Stomp\d+", k))

    def slots(self, tag):
        sec = self.section(tag)
        out = []
        for i in range(self.slot_count(tag)):
            el = sec.find(f"Slot{i}")
            if el is not None:
                out.append(Slot(tag, i, sec.get(f"Stomp{i}", ""), el))
        return out

    def amp(self, tag):
        sec = self.section(tag)
        return sec.get("Model", ""), sec.find("Amp")

    def cab(self, tag):
        sec = self.section(tag)
        return sec.get("CabModel", ""), sec.find("Cab")

    def active_sections(self):
        """Sections that are in the signal path. Every file also holds dormant gear in unused sections."""
        chain = self.chain
        amps = ACTIVE_PATHS.get(chain, "ABC")          # unknown templates (Chain22, legacy): everything is live
        cabs = amps
        chain_el = self.root.find("Chain")
        dual = chain_el is not None and chain_el.get("MonoChainDualCab") == "1"
        if chain == "Chain11Split" or (chain == "Chain11" and dual):
            cabs = "AB"
        act = {"StompA1", "StompA2", "StompStereo", "StompB1", "RackDI", "RackMaster"}
        for p in amps:
            act |= {f"Amp{p}", f"LoopFx{p}"}
        for p in cabs:
            act |= {f"Cab{p}", f"Rack{p}"}
        if "B" in amps:
            act.add("StompB2")
        if "C" in amps:
            act.add("StompB3")
        out = set()
        for tag in act:
            el = self.root.find(tag)
            if el is not None and el.get("Mute") != "1":
                out.add(tag)
        return out

    def flat(self):
        """Every attribute of the document as {'Preset/StompA1/Slot0@Gain': '5.5'}."""
        out = {}

        def walk(el, path):
            for k, v in el.attrib.items():
                out[f"{path}@{k}"] = v
            for child in el:
                walk(child, f"{path}/{child.tag}")

        walk(self.root, "Preset")
        return out

    # ---- editing
    def _check_editable(self):
        if not self.editable:
            raise PresetError("AT4-format preset: read-only")

    def target(self, section, index=None):
        """Element holding the parameters: a slot, the <Amp>/<Cab> child, or the section itself."""
        sec = self.section(section)
        if index is not None:
            el = sec.find(f"Slot{index}")
            if el is None:
                raise KeyError(f"{section} has no slot {index}")
            return el
        if section in AMP_SECTIONS:
            return sec.find("Amp")
        if section in CAB_SECTIONS:
            return sec.find("Cab")
        return sec

    def gear_guid(self, section, index=None):
        sec = self.section(section)
        if index is not None:
            return sec.get(f"Stomp{index}", "")
        if section in AMP_SECTIONS:
            return sec.get("Model", "")
        if section in CAB_SECTIONS:
            return sec.get("CabModel", "")
        return ""

    def holder(self, section, index, name):
        """Element that stores a parameter: a cab's speakers sit on <CabX> itself, the rest on its <Cab>."""
        if index is None and section in CAB_SECTIONS and SPEAKER.fullmatch(name):
            return self.section(section)
        return self.target(section, index)

    def param_names(self, section, index=None):
        """Parameters of a block in file order; a cab lists its speakers first."""
        names = list(self.target(section, index).attrib)
        if index is None and section in CAB_SECTIONS:
            names = [k for k in self.section(section).attrib if SPEAKER.fullmatch(k)] + names
        return names

    def get_param(self, section, index, name):
        return self.holder(section, index, name).get(name)

    def set_param(self, section, index, name, value, create=False):
        self._check_editable()
        el = self.holder(section, index, name)
        if name not in el.attrib and not create:
            where = section if index is None else f"{section}.{index}"
            raise KeyError(f"{where} has no parameter '{name}'")
        el.set(name, fmt_value(value))

    def set_bypass(self, section, index, on):
        self.set_param(section, index, "Bypass", bool(on), create=True)

    def set_gear(self, section, index, guid, params):
        """Put a gear in a slot with exactly these parameters; EMPTY clears the slot."""
        self._check_editable()
        slot = self.target(section, index)
        self.section(section).set(f"Stomp{index}", guid)
        slot.attrib.clear()
        if norm_guid(guid) != norm_guid(EMPTY):
            slot.set("Bypass", "0")
            for k, v in params.items():
                slot.set(k, fmt_value(v))

    def set_amp(self, section, guid, params):
        """Put another amp model in an amp section, with exactly these parameters."""
        self._check_editable()
        self.section(section).set("Model", guid)
        amp = self.target(section)
        amp.attrib.clear()
        for k, v in params.items():
            amp.set(k, fmt_value(v))

    def set_cab(self, section, guid, params):
        """Put another modeled cab in a cab section, ensuring valid speaker slots."""
        self._check_editable()
        sec = self.section(section)
        sec.set("CabModel", guid)
        for i in range(4):
            if not sec.get(f"SpeakerModel{i}"):
                sec.set(f"SpeakerModel{i}", DEFAULT_SPEAKER)
        cab = self.target(section)
        cab.attrib.clear()
        for k, v in params.items():
            cab.set(k, fmt_value(v))

    def set_custom_ir(self, section, name, left, right=None):
        """Load Custom IR audio samples into a cab section, keeping existing IR EQ/level settings if already Custom IR."""
        self._check_editable()
        sec = self.section(section)
        was_ir = norm_guid(sec.get("CabModel")) == norm_guid(CUSTOM_IR)
        sec.set("CabModel", CUSTOM_IR)
        for i in range(4):
            if not sec.get(f"SpeakerModel{i}"):
                sec.set(f"SpeakerModel{i}", DEFAULT_SPEAKER)
        if "IRDecimation" not in sec.attrib:
            sec.set("IRDecimation", "1")
        cab = self.target(section)
        if not was_ir:
            cab.attrib.clear()
            cab.attrib.update(CUSTOM_IR_DEFAULTS)
        else:
            for k, v in CUSTOM_IR_DEFAULTS.items():
                cab.attrib.setdefault(k, v)
        blob_l = ir_to_blob(left)
        blob_r = blob_l if right is None or list(right) == list(left) else ir_to_blob(right)
        cab.set("CustomIRName", str(name))
        cab.set("CustomIRBufferL", blob_l)
        cab.set("CustomIRBufferR", blob_r)

    def load_custom_ir(self, section, wav_path):
        """Read a .wav impulse response and bake it into a cab section as a Custom IR."""
        self._check_editable()
        left, right = read_wav_ir(wav_path)
        self.set_custom_ir(section, Path(wav_path).name, left, right)

    def export_custom_ir(self, section, wav_path):
        """Decode a Custom IR cab's embedded buffers into a 44.1 kHz 32-bit float .wav file."""
        guid, cab = self.cab(section)
        if norm_guid(guid) != norm_guid(CUSTOM_IR) or cab is None:
            raise PresetError(f"{section} is not a Custom IR cab")
        blob_l, blob_r = cab.get("CustomIRBufferL"), cab.get("CustomIRBufferR")
        if not blob_l or not blob_r:
            raise PresetError(f"{section} has no Custom IR audio data")
        _sr, left = blob_to_ir(blob_l)
        right = list(left) if blob_r == blob_l else blob_to_ir(blob_r)[1]
        write_wav_ir(wav_path, left, right)

    def move_slot(self, section, src, dst):
        """Move the gear in slot src to position dst; the gear in between shift by one."""
        self._check_editable()
        sec = self.section(section)
        n = self.slot_count(section)
        guids = [sec.get(f"Stomp{i}") for i in range(n)]
        attrs = [dict(sec.find(f"Slot{i}").attrib) for i in range(n)]
        order = list(range(n))
        order.insert(dst, order.pop(src))
        for new_i, old_i in enumerate(order):
            sec.set(f"Stomp{new_i}", guids[old_i])
            slot = sec.find(f"Slot{new_i}")
            slot.attrib.clear()
            slot.attrib.update(attrs[old_i])

    def transplant_section(self, other, section):
        """Replace a whole section by a deep copy of the same section of another preset."""
        self._check_editable()
        mine = self.section(section)
        pos = list(self.root).index(mine)
        self.root.remove(mine)
        self.root.insert(pos, copy.deepcopy(other.section(section)))

    def set_meta(self, **kw):
        self._check_editable()
        meta = self.section("MetaInfo")
        for k, v in kw.items():
            meta.set(k, v)

    @staticmethod
    def _to_db(text):
        x = float(text)
        return 20 * math.log10(x) if x > 0 else float("-inf")

    @property
    def input_db(self):
        return self._to_db(self.section("Input").get("Input", "1"))

    @property
    def output_db(self):
        return self._to_db(self.section("Output").get("Output", "1"))

    def set_input_db(self, db):
        self.set_param("Input", None, "Input", 10 ** (db / 20), create=True)

    def set_output_db(self, db):
        self.set_param("Output", None, "Output", 10 ** (db / 20), create=True)

    def new_guid(self):
        self._check_editable()
        self.root.set("GUID", str(uuid.uuid4()))
        return self.guid

    # ---- writing
    def to_bytes(self):
        """Same serialisation as at5edit.tostr; keeps the original newline style."""
        r = copy.deepcopy(self.root)
        ET.indent(r, "    ")
        text = '<?xml version="1.0" ?>\n' + ET.tostring(r, encoding="unicode") + "\n"
        if self.newline == "\r\n":
            text = text.replace("\n", "\r\n")
        return text.encode("utf-8")


def iter_gear(preset):
    """Yield (kind, guid, section, slot index or None, parameter element); empty slots are skipped."""
    for tag in SLOT_SECTIONS:
        if preset.root.find(tag) is None:
            continue
        for s in preset.slots(tag):
            if not s.empty:
                yield "fx", s.guid, tag, s.index, s.el
    for tag in AMP_SECTIONS:
        sec = preset.root.find(tag)
        if sec is not None and sec.find("Amp") is not None and sec.get("Model"):
            yield "amp", sec.get("Model"), tag, None, sec.find("Amp")
    for tag in CAB_SECTIONS:
        sec = preset.root.find(tag)
        if sec is not None and sec.find("Cab") is not None and sec.get("CabModel"):
            yield "cab", sec.get("CabModel"), tag, None, sec.find("Cab")


# ----------------------------------------------------------------------------- schema

def _summarize(values):
    """Describe the observed values of one parameter."""
    out = {"n": len(values)}
    if any(len(v) > 200 for v in values):
        out["type"] = "blob"
        return out
    out["mode"] = collections.Counter(values).most_common(1)[0][0]
    nums = []
    for v in values:
        try:
            x = float(v)
        except ValueError:
            nums = None
            break
        if not math.isfinite(x):
            nums = None
            break
        nums.append(x)
    if nums:
        s = sorted(nums)

        def q(p):
            k = (len(s) - 1) * p
            lo = int(k)
            hi = min(lo + 1, len(s) - 1)
            return s[lo] + (s[hi] - s[lo]) * (k - lo)

        out.update(type="bool01" if set(values) <= {"0", "1"} else "num",
                   min=s[0], max=s[-1], median=q(0.5), p05=q(0.05), p95=q(0.95))
        return out
    distinct = sorted(set(values))
    if len(distinct) <= 40:
        out.update(type="enum", values=distinct)
    else:
        out["type"] = "text"
    return out


def build_schema(cfg, catalog):
    """Scan the factory presets: which parameters does each gear GUID carry, and with which values."""
    obs = {}
    for path, source in iter_preset_files(cfg):
        if source != "factory":
            continue
        try:
            p = Preset.load(path)
        except (PresetError, OSError):
            continue
        if not p.editable:
            continue
        for kind, guid, _sec, _idx, el in iter_gear(p):
            e = obs.setdefault(norm_guid(guid), {"kind": kind, "n": 0, "params": {}})
            e["n"] += 1
            for k, v in el.attrib.items():
                e["params"].setdefault(k, []).append(v)
    out = {}
    for g, e in obs.items():
        params = {}
        for k, values in e["params"].items():
            info = _summarize(values)
            info["presence"] = round(len(values) / e["n"], 3)
            params[k] = info
        out[g] = {"kind": e["kind"], "name": catalog.name(g), "n": e["n"], "params": params}
    return out


class Schema:
    def __init__(self, data, overrides=None):
        self.data = data
        o = overrides or {}

        def keyed(d):
            return {norm_guid(k): v for k, v in d.items()}

        self.renames = keyed(o.get("renames", {}))
        self.over_params = keyed(o.get("params", {}))
        self.channels = keyed(o.get("channels", {}))
        self.notes = keyed(o.get("notes", {}))
        self._owners = {}
        for g, e in data.items():
            if e["kind"] == "amp":
                for k in e["params"]:
                    self._owners.setdefault(k, set()).add(g)

    @classmethod
    def for_config(cls, cfg, catalog, rebuild=False):
        path = cfg.data_dir / "param_schema.json"
        if path.is_file() and not rebuild:
            data = json.loads(path.read_text(encoding="utf-8"))
        else:
            data = build_schema(cfg, catalog)
            cfg.data_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=1), encoding="utf-8")
        opath = cfg.data_dir / "schema_overrides.json"
        overrides = json.loads(opath.read_text(encoding="utf-8")) if opath.is_file() else {}
        return cls(data, overrides)

    def gear(self, guid):
        return self.data.get(norm_guid(guid))

    def known(self, guid, name):
        """True / False, or None when the gear has no factory reference at all."""
        g = self.gear(guid)
        return None if g is None else name in g["params"]

    def owners(self, name):
        """Normalised GUIDs of the amps that have a parameter with this exact name."""
        return self._owners.get(name, set())

    def rename(self, guid, name):
        return self.renames.get(norm_guid(guid), {}).get(name, "")

    def note(self, guid):
        return self.notes.get(norm_guid(guid), "")

    def param(self, guid, name):
        g = self.gear(guid)
        info = dict(g["params"].get(name, {})) if g else {}
        for pattern, extra in self.over_params.get(norm_guid(guid), {}).items():
            if fnmatch.fnmatchcase(name, pattern):
                info.update(extra)
        return info

    def scale(self, guid, name):
        info = self.param(guid, name)
        if "scale" in info:
            return info["scale"]
        kind = info.get("type")
        if kind == "bool01":
            return "bool"
        if kind == "enum":
            return "enum"
        if kind == "num" and info["min"] >= 0 and info["max"] <= 10:
            return "knob10"
        return "raw"

    def to_display(self, guid, name, stored):
        scale = self.scale(guid, name)
        if scale == "linear_amp":
            x = float(stored)
            return (20 * math.log10(x) if x > 0 else float("-inf")), "dB"
        unit = {"db": "dB", "hz": "Hz", "ms": "ms"}.get(scale, "")
        try:
            return float(stored), unit
        except ValueError:
            return stored, unit

    def from_display(self, guid, name, shown):
        if self.scale(guid, name) == "linear_amp":
            return fmt_value(10 ** (float(shown) / 20))
        return fmt_value(shown)

    def defaults(self, guid):
        """Factory attribute set of a gear: every parameter present in at least 95 % of the presets."""
        g = self.gear(guid)
        out = {}
        if g is None:
            return out
        for k, info in g["params"].items():
            if info["presence"] < 0.95 or info["type"] in ("blob", "text"):
                continue
            out[k] = info["mode"] if info["type"] in ("bool01", "enum") else fmt_value(info["median"])
        return out

    def cab_defaults(self, guid):
        """Factory attribute set for a modeled cab, falling back to a reference cab when unobserved."""
        out = self.defaults(guid)
        if out:
            return out
        ref = next((g for g, e in sorted(self.data.items()) if e["kind"] == "cab" and e["n"] >= 5), None)
        return self.defaults(ref) if ref else {}

    def channel_filter(self, guid, el):
        """Predicate telling which amp knobs are live for the selected channel.

        Returns None for a multi-channel amp without a channel map in the overrides:
        the knobs of its dormant channels hold constants, so a range check means nothing."""
        ch = self.channels.get(norm_guid(guid))
        g = self.gear(guid) or {"params": {}}
        if ch is None:
            multi = any(re.match(r"(?i)ch(annel|\d)", k) for k in g["params"])
            return None if multi else (lambda name: True)
        selected = ch["map"].get(el.get(ch["selector"], ""))
        if selected is None:
            return None
        others = [rx for rx in ch["map"].values() if rx != selected]
        return lambda name: not any(re.match(rx, name) for rx in others)


# ----------------------------------------------------------------------------- lint

@dataclass
class Finding:
    rule: str
    severity: str        # error | warning | info
    section: str
    index: object        # slot index, or None (amp, cab, or the section itself)
    param: str
    message: str
    fix: str = ""


SEVERITY = {"R01": "error", "R02": "error", "R03": "warning", "R04": "warning", "R05": "error",
            "R06": "error", "R07": "error", "R08": "warning", "R09": "warning", "R10": "info", "R11": "warning"}
SAFE_FIXES = ("rename:", "add_missing", "new_guid", "tonex_cab_off", "cab_unbypass")
IGNORED_PARAMS = {"FullScreen", "GUILoadComplete"}     # written by AmpliTube 5.10, absent from factory presets
MIN_MARGIN = {"knob10": 1.0, "db": 3.0, "hz": 100.0, "ms": 20.0}
IR_BLOB_LEN = 10939                                    # base64 of 2 float32 header values + 2048 float32 samples
NOISE_GATE = norm_guid("0455f997-43ca-4c9b-9269-286a19d10d48")
DIME_GATE = norm_guid("5aa37004-52de-4846-bb7b-1816d98562de")
WHITE_2A = norm_guid("719106ad-5c84-4f94-a9db-eb3264281314")


def _finding(rule, section, index, param, message, fix=""):
    return Finding(rule, SEVERITY.get(rule, "info"), section, index, param, message, fix)


def is_safe_fix(finding):
    """Safe fixes never discard a value the user typed; 'remove' and 'reset_amp' do."""
    return bool(finding.fix) and finding.fix.startswith(SAFE_FIXES)


RULES = {   # rule: (title, what to do when there is no automatic fix)
    "R01": ("unreadable file", "Restore a working version from History, or repair the XML by hand."),
    "R02": ("unknown gear", "Replace the gear (right-click the block, Replace...), or pick another mic or "
                            "speaker in the cab's parameters."),
    "R03": ("unknown parameter", ""),
    "R04": ("missing parameters", ""),
    "R05": ("parameters of another amp", ""),
    "R06": ("broken Custom IR", "Load the IR again in AmpliTube and save the preset from there."),
    "R07": ("TONEX cab", ""),
    "R08": ("outside the factory range", "Nothing to do if you meant it. Otherwise bring the knob back into "
                                         "the green stretch of its slider."),
    "R09": ("duplicate GUID", ""),
    "R10": ("missing tag", "Pick a Style and a Type in the Meta tab."),
    "R11": ("broken Program Change", "Reassign or clear this slot in AmpliTube's MIDI Program Change list."),
    "H01": ("house rule", "Advice only: change the chain if you agree."),
    "H02": ("house rule", "Advice only: change the chain if you agree."),
    "H03": ("house rule", "Advice only: change the chain if you agree."),
}


def fix_plan(finding):
    """How a finding gets fixed, as (kind, what happens). kind is 'auto' (safe, part of fix-all), 'asks'
    (it discards values, so it is confirmed first) or 'manual' (no automatic fix: the text says what to do)."""
    fix = finding.fix
    if fix.startswith("rename:"):
        return "auto", f"renames {finding.param} to {fix.split(':', 1)[1]} and keeps its value"
    plans = {"add_missing": ("auto", "adds the missing parameters with their factory values"),
             "new_guid": ("auto", "gives this preset a new GUID"),
             "tonex_cab_off": ("auto", "turns the TONEX capture cab off"),
             "cab_unbypass": ("auto", "turns the cab section back on"),
             "remove": ("asks", f"deletes {finding.param} and the value it holds"),
             "reset_amp": ("asks", "puts every amp parameter back to its factory value: your settings are lost")}
    if fix in plans:
        return plans[fix]
    return "manual", RULES.get(finding.rule, ("", ""))[1] or "No automatic fix."


def lint_path(path, catalog, schema, dup_guids=(), house_rules=False):
    try:
        p = Preset.load(path)
    except (PresetError, OSError) as e:
        return None, [_finding("R01", "", None, "", str(e))]
    return p, lint(p, catalog, schema, dup_guids, house_rules)


def lint(preset, catalog, schema, dup_guids=(), house_rules=False):
    """Every finding on a preset, rule group by rule group. A read-only (factory) preset is not linted."""
    if not preset.editable:
        return []
    active = preset.active_sections()
    out = [*_unknown_gear(preset, catalog)]
    for kind, guid, sec, idx, el in iter_gear(preset):
        if sec in active:
            out += _schema_findings(kind, guid, sec, idx, el, catalog, schema)
    out += [*_custom_ir(preset, active), *_tonex_cab(preset, active), *_identity(preset, dup_guids)]
    if house_rules:
        out += _house_rules(preset, active)
    return out


def _unknown_gear(preset, catalog):
    """R02: a gear, mic or speaker GUID that AmpliTube does not know, anywhere in the file."""
    for _kind, guid, sec, idx, _el in iter_gear(preset):
        if catalog.get(guid) is None:
            yield _finding("R02", sec, idx, "", f"gear GUID {guid} is not in the catalogue")
    for sec in CAB_SECTIONS:
        s = preset.root.find(sec)
        if s is None:
            continue
        refs = [(k, v) for k, v in s.attrib.items() if SPEAKER.fullmatch(k)]
        cab = s.find("Cab")
        if cab is not None:
            refs += [(k, cab.get(k)) for k in ("Mic0Model", "Mic1Model")]
        for k, v in refs:
            if norm_guid(v) and catalog.get(v) is None:
                yield _finding("R02", sec, None, k, f"{k} GUID {v} is not in the catalogue")


def _schema_findings(kind, guid, sec, idx, el, catalog, schema):
    """R03 R04 R05 R08: one live gear against what the factory presets do with it."""
    g = schema.gear(guid)
    if catalog.get(guid) is None or g is None or g["n"] < 3:
        return []
    name = catalog.name(guid)
    unknown = [k for k in el.attrib if k not in g["params"] and k not in IGNORED_PARAMS]
    foreign = [k for k in unknown if kind == "amp" and schema.owners(k)]
    if foreign:                                  # another amp's parameters: one finding, not one per name
        other = catalog.name(sorted(schema.owners(foreign[0]))[0])
        return [_finding("R05", sec, idx, "", f"{len(foreign)} parameters belong to {other}, not to {name}",
                         "reset_amp")]
    out = []
    for k in unknown:
        new = schema.rename(guid, k)
        hint = f" (factory name: '{new}')" if new else ""
        out.append(_finding("R03", sec, idx, k, f"{name} has no parameter '{k}' in any factory preset{hint}",
                            f"rename:{new}" if new else "remove"))
    if g["n"] >= 5:
        missing = [k for k, info in g["params"].items()
                   if info["presence"] >= 0.95 and k not in el.attrib and k not in IGNORED_PARAMS]
        if missing:
            shown = ", ".join(missing[:4]) + (f" and {len(missing) - 4} more" if len(missing) > 4 else "")
            out.append(_finding("R04", sec, idx, ",".join(missing), f"{name} normally also has: {shown}",
                                "add_missing"))
    live = schema.channel_filter(guid, el) if kind == "amp" else (lambda _name: True)
    if live is None:
        return out
    for k, v in el.attrib.items():
        info = schema.param(guid, k)
        if not info or info.get("type") != "num" or info.get("n", 0) < 5 or not live(k):
            continue
        try:
            x = float(v)
        except ValueError:
            continue
        margin = max(0.25 * (info["max"] - info["min"]), MIN_MARGIN.get(schema.scale(guid, k), 0.0))
        if x < info["min"] - margin or x > info["max"] + margin:
            out.append(_finding("R08", sec, idx, k,
                                f"{name} {k}={v} is outside the factory range {info['min']:g}..{info['max']:g}"))
    return out


def _custom_ir(preset, active):
    """R06: a Custom IR cab whose sample blobs are missing or the wrong size."""
    for sec in CAB_SECTIONS:
        if sec not in active:
            continue
        guid, cab = preset.cab(sec)
        if norm_guid(guid) != norm_guid(CUSTOM_IR) or cab is None:
            continue
        for k in ("CustomIRBufferL", "CustomIRBufferR"):
            blob = cab.get(k)
            if blob is None:
                yield _finding("R06", sec, None, k, f"Custom IR cab has no {k}")
            elif len(blob) != IR_BLOB_LEN:
                yield _finding("R06", sec, None, k, f"{k} is {len(blob)} characters, expected {IR_BLOB_LEN}")


def _tonex_cab(preset, active):
    """R07: a TONEX capture's own cab against the cab section - two cabs in series, or none at all."""
    for letter in "ABC":
        amp_sec = f"Amp{letter}"
        if amp_sec not in active:
            continue
        guid, amp = preset.amp(amp_sec)
        if norm_guid(guid) != norm_guid(TONEX) or amp is None:
            continue
        cabs = [f"Cab{letter}"]
        if letter == "A" and "CabB" in active and "AmpB" not in active:
            cabs.append("CabB")
        cabs = [c for c in cabs if preset.root.find(c) is not None]
        on = [c for c in cabs if c in active and preset.section(c).get("Bypass") != "1"]
        vir = amp.get("CabVIREnable", "On") == "On"
        amp_only = amp.get("ToneModelName", "").rstrip().endswith("(Amp)")
        if vir and on and not amp_only:
            yield _finding("R07", amp_sec, None, "CabVIREnable",
                           "the TONEX capture cab and the cab section are both on: two cabs in series",
                           "tonex_cab_off")
        if not vir and cabs and not on:
            yield _finding("R07", cabs[0], None, "Bypass",
                           "the TONEX cab is off and the cab section is bypassed: no cab at all", "cab_unbypass")


def _identity(preset, dup_guids):
    """R09 R10: a GUID shared with another file, and the Style / Type tags the browser filters on."""
    if preset.guid and preset.guid in dup_guids:
        yield _finding("R09", "Preset", None, "GUID", "another preset file has the same GUID", "new_guid")
    meta = preset.root.find("MetaInfo")
    if meta is not None:
        for k in ("Style", "Type"):
            if meta.get(k, "") in ("", "None"):
                yield _finding("R10", "MetaInfo", None, k, f"MetaInfo {k} is empty")


def lint_pc_map(presets_dir, ik_path=None):
    """R11: ProgramChangePresetList.ik slots pointing to preset files that do not exist."""
    presets_dir = Path(presets_dir)
    ik_path = Path(ik_path) if ik_path else presets_dir.parent / "ProgramChangePresetList.ik"
    if not ik_path.is_file():
        return []
    try:
        root = ET.fromstring(ik_path.read_bytes().decode("utf-8", errors="replace").lstrip("\ufeff"))
    except (ET.ParseError, OSError) as e:
        return [_finding("R01", "ProgramChangeMap", None, "", str(e))]
    slots = []
    for k, v in root.attrib.items():
        m = re.fullmatch(r"PC(\d+)", k)
        if m and v:
            slots.append((int(m.group(1)), k, v))
    return [_finding("R11", "ProgramChangeMap", num, key, f"{key} points to missing preset '{rel}'")
            for num, key, rel in sorted(slots) if not (presets_dir / rel).is_file()]


def _house_rules(preset, active):
    """House rules (house_rules in tonelab_config.json): the author's conventions for an EMG 81 pickup.
    Informational only."""
    out, gates = [], []
    for kind, guid, sec, idx, el in iter_gear(preset):
        if kind != "fx" or sec not in active or el.get("Bypass") == "1":
            continue
        g = norm_guid(guid)
        if g in (NOISE_GATE, DIME_GATE) and sec.startswith("Stomp"):
            gates.append((sec, idx))
        if g == DIME_GATE:
            out.append(Finding("H01", "info", sec, idx, "",
                               "Dime Noise Gate is a 1:2 expander: it chokes pinch harmonics with the EMG 81"))
    if len(gates) > 1:
        out.append(Finding("H02", "info", gates[1][0], gates[1][1], "", "more than one gate before the amp"))
    if "RackMaster" in active:
        live = [s for s in preset.slots("RackMaster") if not s.empty and not s.bypassed]
        if live and norm_guid(live[-1].guid) == WHITE_2A:
            out.append(Finding("H03", "info", "RackMaster", live[-1].index, "",
                               "White 2A is a compressor, not a limiter: peaks are not caught"))
    return out


def apply_fix(preset, finding, schema):
    """Apply one fix in memory. Returns True when the preset changed."""
    fix = finding.fix
    if not fix:
        return False
    if fix == "new_guid":
        preset.new_guid()
        return True
    if fix == "tonex_cab_off":
        preset.set_param(finding.section, None, "CabVIREnable", "Off", create=True)
        return True
    if fix == "cab_unbypass":
        preset.section(finding.section).set("Bypass", "0")
        return True
    el = preset.target(finding.section, finding.index)
    guid = preset.gear_guid(finding.section, finding.index)
    if fix.startswith("rename:"):
        new = fix.split(":", 1)[1]
        if finding.param not in el.attrib:
            return False
        items = [(new if k == finding.param else k, v) for k, v in el.attrib.items() if k != new]
        el.attrib.clear()
        el.attrib.update(items)
        return True
    if fix == "remove":
        return el.attrib.pop(finding.param, None) is not None
    if fix == "add_missing":
        changed = False
        for k, v in schema.defaults(guid).items():
            if k not in el.attrib:
                el.set(k, v)
                changed = True
        return changed
    if fix == "reset_amp":
        el.attrib.clear()
        el.attrib.update(schema.defaults(guid))
        return True
    return False


# ----------------------------------------------------------------------------- diff

@dataclass
class Change:
    kind: str        # changed | added | removed | moved | gear_added | gear_removed
    where: str       # "Input", "StompB1[6 Band EQ]", "AmpA[Darrell 100]", "Studio"...
    name: str        # parameter name ('' for gear-level changes)
    a: str
    b: str


def _disp(value, catalog):
    """Readable form of an attribute value: gear name for a GUID, short hash for a blob."""
    if value is None:
        return ""
    if re.fullmatch(r"[0-9a-fA-F-]{32,36}", value) and catalog.get(value):
        return catalog.name(value)
    if len(value) > 200:
        return f"<blob {hashlib.sha1(value.encode('utf-8')).hexdigest()[:8]}>"
    return value


def _attr_changes(out, where, ea, eb, catalog, skip=None, strip_suffix=False):
    a = dict(ea.attrib) if ea is not None else {}
    b = dict(eb.attrib) if eb is not None else {}
    for k in list(a) + [k for k in b if k not in a]:
        if skip and skip(k):
            continue
        va, vb = a.get(k), b.get(k)
        if va == vb:
            continue
        kind = "changed" if va is not None and vb is not None else ("added" if va is None else "removed")
        name = k.rsplit("_", 1)[0] if strip_suffix and "_" in k else k
        out.append(Change(kind, where, name, _disp(va, catalog), _disp(vb, catalog)))


def _tree_changes(out, where, ea, eb, catalog):
    _attr_changes(out, where, ea, eb, catalog)
    tags = [c.tag for c in ea] if ea is not None else []
    tags += [c.tag for c in eb if c.tag not in tags] if eb is not None else []
    for tag in tags:
        _tree_changes(out, f"{where}/{tag}",
                      ea.find(tag) if ea is not None else None,
                      eb.find(tag) if eb is not None else None, catalog)


def _unit_changes(out, tag, ea, eb, model_attr, child, catalog, strip_suffix):
    """Amp or cab: section attributes, then the parameters when both sides hold the same model."""
    _attr_changes(out, tag, ea, eb, catalog)
    if norm_guid(ea.get(model_attr)) != norm_guid(eb.get(model_attr)):
        return                                      # different gear: the knobs are not comparable
    where = f"{tag}[{catalog.name(ea.get(model_attr))}]"
    _attr_changes(out, where, ea.find(child), eb.find(child), catalog, strip_suffix=strip_suffix)


def _slot_changes(out, tag, a, b, catalog):
    _attr_changes(out, tag, a.section(tag), b.section(tag), catalog,
                  skip=lambda k: re.fullmatch(r"Stomp\d+", k) is not None)
    ua = [s for s in a.slots(tag) if not s.empty]
    ub = [s for s in b.slots(tag) if not s.empty]
    matcher = difflib.SequenceMatcher(None, [norm_guid(s.guid) for s in ua],
                                      [norm_guid(s.guid) for s in ub], autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            for sa, sb in zip(ua[i1:i2], ub[j1:j2]):
                where = f"{tag}[{catalog.name(sa.guid)}]"
                if sa.index != sb.index:
                    out.append(Change("moved", where, "", f"slot {sa.index}", f"slot {sb.index}"))
                _attr_changes(out, where, sa.el, sb.el, catalog)
            continue
        for s in ua[i1:i2]:
            out.append(Change("gear_removed", f"{tag}[{catalog.name(s.guid)}]", "", f"slot {s.index}", ""))
        for s in ub[j1:j2]:
            out.append(Change("gear_added", f"{tag}[{catalog.name(s.guid)}]", "", "", f"slot {s.index}"))


def diff(a, b, catalog, active_only=True):
    """Semantic difference between two presets: slots aligned by gear, blobs shortened."""
    out = []
    _attr_changes(out, "Preset", a.root, b.root, catalog)
    live = a.active_sections() | b.active_sections()
    tags = [c.tag for c in a.root] + [c.tag for c in b.root if a.root.find(c.tag) is None]
    for tag in tags:
        ea, eb = a.root.find(tag), b.root.find(tag)
        gear_section = tag in SLOT_SECTIONS or tag in AMP_SECTIONS or tag in CAB_SECTIONS
        if active_only and gear_section and tag not in live:
            continue
        if ea is None or eb is None:
            out.append(Change("added" if ea is None else "removed", tag, "", "", ""))
        elif tag in SLOT_SECTIONS:
            _slot_changes(out, tag, a, b, catalog)
        elif tag in AMP_SECTIONS:
            _unit_changes(out, tag, ea, eb, "Model", "Amp", catalog, True)
        elif tag in CAB_SECTIONS:
            _unit_changes(out, tag, ea, eb, "CabModel", "Cab", catalog, False)
        else:
            _tree_changes(out, tag, ea, eb, catalog)
    return out


# ----------------------------------------------------------------------------- index

INDEX_SQL = """
create table if not exists presets(
    id integer primary key, path text unique, source text, size integer, mtime real, sha1 text,
    guid text default '', fmt text default '', version text default '', chain text default '',
    name text, errors integer default 0, warnings integer default 0, broken text default '');
create table if not exists gear(preset_id integer, section text, slot integer, kind text,
    guid text, name text, bypass integer, active integer);
create table if not exists params(preset_id integer, section text, slot integer, name text, value real);
create table if not exists meta(preset_id integer, key text, value text);
create virtual table if not exists fts using fts5(name, body, tokenize='trigram');
create index if not exists gear_preset on gear(preset_id);
create index if not exists gear_guid on gear(guid);
create index if not exists params_preset on params(preset_id);
create index if not exists params_name on params(name);
create index if not exists meta_preset on meta(preset_id);
"""
META_KEYS = ("Description", "Style", "SoundCharacter", "Instrument", "Artist", "Band", "Song", "Album",
             "KeyWords", "Type")
QUERY_FIELDS = ("amp", "cab", "fx", "mic", "ir", "chain", "src", "tag", "is", "p")
_TOKEN = re.compile(r'(-?)(?:([A-Za-z]+):)?(?:"([^"]*)"|(\S+))')


def parse_query(query):
    """'amp:"brit 8000" -fx:overscream bodom' -> [(False,'amp','brit 8000'), (True,'fx','overscream'), (False,None,'bodom')]."""
    out = []
    for neg, fld, quoted, bare in _TOKEN.findall(query or ""):
        value = (bare if bare else quoted).strip('"')
        fld = fld.lower()
        if fld and fld not in QUERY_FIELDS:
            value, fld = f"{fld}:{value}", ""
        if value:
            out.append((neg == "-", fld or None, value))
    return out


class Index:
    def __init__(self, cfg, catalog):
        self.cfg, self.catalog = cfg, catalog
        self.db = sqlite3.connect(str(cfg.index_db))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(INDEX_SQL)

    def close(self):
        self.db.close()

    # ---- building
    def refresh(self, lint_fn=None, rebuild=False):
        """Re-read the files whose size or date changed. lint_fn(preset) -> findings fills the counters."""
        if rebuild:
            for table in ("presets", "gear", "params", "meta", "fts"):
                self.db.execute(f"delete from {table}")
        known = {r["path"]: r for r in self.db.execute("select id, path, source, size, mtime from presets")}
        seen, updated = set(), 0
        for path, source in iter_preset_files(self.cfg):
            key = str(path)
            seen.add(key)
            st = path.stat()
            row = known.get(key)
            if (row and row["size"] == st.st_size and abs(row["mtime"] - st.st_mtime) < 1e-6
                    and row["source"] == source):          # a folder can change source in the config
                continue
            if row:
                self._drop(row["id"])
            self._add(path, source, st, lint_fn)
            updated += 1
        for key, row in known.items():
            if key not in seen:
                self._drop(row["id"])
        self.db.commit()
        total = self.db.execute("select count(*) from presets").fetchone()[0]
        return {"total": total, "updated": updated}

    def _drop(self, pid):
        for table in ("gear", "params", "meta"):
            self.db.execute(f"delete from {table} where preset_id = ?", (pid,))
        self.db.execute("delete from fts where rowid = ?", (pid,))
        self.db.execute("delete from presets where id = ?", (pid,))

    def _add(self, path, source, st, lint_fn):
        raw = path.read_bytes()
        cur = self.db.cursor()
        base = (str(path), source, st.st_size, st.st_mtime, sha1(raw), path.stem)
        try:
            p = Preset.from_bytes(raw, path)
        except PresetError as e:
            cur.execute("insert into presets(path, source, size, mtime, sha1, name, broken) values(?,?,?,?,?,?,?)",
                        base + (str(e),))
            cur.execute("insert into fts(rowid, name, body) values(?,?,?)", (cur.lastrowid, path.stem, ""))
            return
        errors = warnings = 0
        if lint_fn:
            findings = lint_fn(p)
            errors = sum(f.severity == "error" for f in findings)
            warnings = sum(f.severity == "warning" for f in findings)
        cur.execute("insert into presets(path, source, size, mtime, sha1, name, guid, fmt, version, chain, errors, warnings)"
                    " values(?,?,?,?,?,?,?,?,?,?,?,?)",
                    base + (p.guid, p.fmt, p.version, p.chain, errors, warnings))
        pid = cur.lastrowid
        active = p.active_sections()
        gear_rows, param_rows, meta_rows, words = [], [], [], []
        for kind, guid, sec, idx, el in iter_gear(p):
            on = sec in active
            slot = -1 if idx is None else idx
            name = self.catalog.name(guid)
            gear_rows.append((pid, sec, slot, kind, norm_guid(guid), name, int(el.get("Bypass") == "1"), int(on)))
            if not on:
                continue
            words.append(name)
            if el.get("ToneModelName"):
                words.append(el.get("ToneModelName"))
            for k, v in el.attrib.items():
                try:
                    x = float(v)
                except ValueError:
                    continue
                if math.isfinite(x):
                    param_rows.append((pid, sec, slot, k.rsplit("_", 1)[0] if kind == "amp" and "_" in k else k, x))
        for sec in CAB_SECTIONS:
            s = p.root.find(sec)
            cab = s.find("Cab") if s is not None else None
            if cab is None or sec not in active:
                continue
            for i, k in enumerate(("Mic0Model", "Mic1Model")):
                if cab.get(k):
                    name = self.catalog.name(cab.get(k))
                    gear_rows.append((pid, sec, i, "mic", norm_guid(cab.get(k)), name, 0, 1))
                    words.append(name)
            if norm_guid(s.get("CabModel")) == norm_guid(CUSTOM_IR) and cab.get("CustomIRName"):
                meta_rows.append((pid, "ir", cab.get("CustomIRName")))
                words.append(cab.get("CustomIRName"))
        meta = p.root.find("MetaInfo")
        if meta is not None:
            for k in META_KEYS:
                v = meta.get(k, "")
                if v and v != "None":
                    meta_rows.append((pid, k, v))
                    words.append(v)
        cur.executemany("insert into gear values(?,?,?,?,?,?,?,?)", gear_rows)
        cur.executemany("insert into params values(?,?,?,?,?)", param_rows)
        cur.executemany("insert into meta values(?,?,?)", meta_rows)
        cur.execute("insert into fts(rowid, name, body) values(?,?,?)", (pid, path.stem, " ".join(words)))

    # ---- querying
    def duplicate_guids(self):
        """Preset GUIDs carried by more than one file of the library (workspace copies do not count)."""
        rows = self.db.execute("select guid from presets where guid != '' and source != 'workspace'"
                               " group by guid having count(*) > 1")
        return {r["guid"] for r in rows}

    def meta_values(self, key, limit=40):
        """Values seen for a MetaInfo key across the library, most frequent first."""
        rows = self.db.execute("select value from meta where key = ? group by value order by count(*) desc, value"
                               " limit ?", (key, limit))
        return [r["value"] for r in rows]

    def search(self, query, limit=500):
        where, args = [], []
        for negated, fld, value in parse_query(query):
            cond, a = self._condition(fld, value)
            where.append(f"{'not ' if negated else ''}({cond})")
            args += a
        sql = "select p.* from presets p"
        if where:
            sql += " where " + " and ".join(where)
        sql += " order by p.name collate nocase limit ?"
        return self.db.execute(sql, args + [limit]).fetchall()

    def _condition(self, fld, value):
        like = f"%{value}%"
        if fld in ("amp", "cab", "fx", "mic"):
            guids = sorted(self.catalog.find(fld, value))
            if not guids:
                return "0", []
            marks = ",".join("?" * len(guids))
            return (f"p.id in (select preset_id from gear where active = 1 and kind = ? and guid in ({marks}))",
                    [fld] + guids)
        if fld == "ir":
            return "p.id in (select preset_id from meta where key = 'ir' and value like ?)", [like]
        if fld == "chain":
            return "p.chain like ?", [like]
        if fld == "src":
            return "p.source = ?", [value.lower()]
        if fld == "tag":
            return "p.id in (select preset_id from meta where key != 'ir' and value like ?)", [like]
        if fld == "is":
            v = value.lower()
            if v == "customir":
                return "p.id in (select preset_id from gear where active = 1 and guid = ?)", [norm_guid(CUSTOM_IR)]
            if v == "tonex":
                return ("p.id in (select preset_id from gear where active = 1 and guid in (?, ?))",
                        [norm_guid(TONEX), norm_guid(TONEX_STOMP)])
            if v == "multiamp":
                return "p.chain in ('Chain12', 'Chain13', 'Chain22')", []
            if v == "lint":
                return "(p.errors + p.warnings) > 0", []
            if v == "broken":
                return "p.broken != ''", []
            return "0", []
        if fld == "p":
            m = re.fullmatch(r"(\w+?)(>=|<=|>|<|=)(-?\d+(?:[.,]\d+)?)", value)
            if not m:
                return "0", []
            number = float(m.group(3).replace(",", "."))
            return (f"p.id in (select preset_id from params where name = ? collate nocase and value {m.group(2)} ?)",
                    [m.group(1), number])
        return "p.id in (select rowid from fts where name like ? or body like ?)", [like, like]


# ----------------------------------------------------------------------------- store

class ConflictError(Exception):
    """The file changed on disk after the preset was loaded."""


JOURNAL_SQL = """
create table if not exists journal(
    id integer primary key, path text, sha1 text, parent text, ts text,
    origin text, note text default '', keeper integer default 0, extra text default '{}');
create index if not exists journal_path on journal(path);
"""


def amplitube_running():
    """AmpliTube keeps the loaded preset in memory and overwrites the file when saved from its own UI."""
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq AmpliTube 5.exe", "/NH"], capture_output=True,
                             timeout=10, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return b"AmpliTube 5.exe" in out


class Store:
    """Version store and the single write path for preset files."""

    def __init__(self, cfg):
        self.cfg = cfg
        cfg.versions_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(cfg.journal_db))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(JOURNAL_SQL)

    def close(self):
        self.db.close()

    # ---- versions
    @staticmethod
    def _key(path):
        """One journal key per file, whatever the spelling of its path."""
        return str(Path(path).resolve())

    def _put(self, data):
        sha = sha1(data)
        target = self.cfg.versions_dir / f"{sha}.at5p"
        if not target.exists():
            target.write_bytes(data)
        return sha

    def read_version(self, sha):
        return (self.cfg.versions_dir / f"{sha}.at5p").read_bytes()

    def head(self, path):
        row = self.db.execute("select sha1 from journal where path = ? order by id desc limit 1",
                              (self._key(path),)).fetchone()
        return row["sha1"] if row else None

    def _record(self, path, data, origin, note=""):
        sha = self._put(data)
        parent = self.head(path)
        if parent == sha:
            return sha
        ts = datetime.datetime.now().isoformat(timespec="seconds")
        self.db.execute("insert into journal(path, sha1, parent, ts, origin, note) values(?,?,?,?,?,?)",
                        (self._key(path), sha, parent or "", ts, origin, note))
        self.db.commit()
        return sha

    def history(self, path):
        rows = self.db.execute("select id, sha1, parent, ts, origin, note, keeper from journal"
                               " where path = ? order by id desc", (self._key(path),))
        return [dict(r) for r in rows]

    def set_keeper(self, row_id, on):
        self.db.execute("update journal set keeper = ? where id = ?", (int(bool(on)), row_id))
        self.db.commit()

    def scan_external(self, paths):
        """Record files this store has never seen (baseline) or that changed outside it (external)."""
        count = 0
        for path in paths:
            path = Path(path)
            if not path.is_file():
                continue
            data = path.read_bytes()
            head = self.head(path)
            if head != sha1(data):
                self._record(path, data, "external" if head else "baseline")
                count += 1
        return count

    # ---- writing
    def _write(self, path, data, origin, note):
        path = Path(path)
        if self.cfg.source_of(path) == "factory":
            raise PermissionError(f"factory preset is read-only, fork it first: {path.name}")
        Preset.from_bytes(data)                           # refuse to write anything that does not read back
        if path.exists():
            self.scan_external([path])
        tmp = path.with_name(path.name + ".tmp~")
        try:
            tmp.write_bytes(data)
            os.replace(tmp, path)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        if path.read_bytes() != data:
            raise OSError(f"verification failed after writing {path}")
        return self._record(path, data, origin, note)

    def save(self, preset, path=None, origin="ui", note="", force=False):
        """Write a preset through the version store. Raises ConflictError when the file changed on disk."""
        path = Path(path) if path else preset.path
        if path is None:
            raise ValueError("no path to save to")
        same_file = preset.path is not None and Path(preset.path).resolve() == path.resolve()
        if same_file and path.exists() and preset.loaded_sha and not force:
            if sha1(path.read_bytes()) != preset.loaded_sha:
                raise ConflictError(f"{path.name} changed on disk since it was loaded")
        data = preset.to_bytes()
        sha = self._write(path, data, origin, note)
        preset.path, preset.raw, preset.loaded_sha = path, data, sha
        return sha

    def restore(self, path, sha, note=""):
        """Put back the exact bytes of an earlier version."""
        return self._write(path, self.read_version(sha), "restore", note or f"restore {sha[:8]}")

    def fork(self, src, new_name=None, data=None):
        """Copy a preset (or, with data, an earlier version of it) into the library root, with a new GUID."""
        src = Path(src)
        p = Preset.from_bytes(data, src) if data is not None else Preset.load(src)
        p.new_guid()
        stem = new_name or f"{src.stem} (fork)"
        dest = self.cfg.presets_dir / f"{stem}.at5p"
        n = 2
        while dest.exists():
            dest = self.cfg.presets_dir / f"{stem} ({n}).at5p"
            n += 1
        self._write(dest, p.to_bytes(), "fork", f"fork of {src.name}")
        return dest


# ----------------------------------------------------------------------------- cli

class UsageError(Exception):
    """A request that cannot be carried out; the message is shown to the user."""


def parse_value(text):
    """Numeric entry from the CLI or the UI: accepts a decimal comma, refuses NaN and infinities."""
    t = text.strip()
    if re.fullmatch(r"[-+]?(\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][-+]?\d+)?", t):
        return float(t.replace(",", "."))
    if t.lower().lstrip("+-") in ("nan", "inf", "infinity"):
        raise ValueError(f"not a finite number: {text}")
    return t


def parse_target(spec):
    """'StompA1.1.Level=5.2' -> ('StompA1', 1, 'Level', '5.2'); 'AmpA.Bass_X=4' -> ('AmpA', None, 'Bass_X', '4')."""
    left, eq, value = spec.partition("=")
    parts = left.split(".")
    if not eq or not all(parts):
        raise ValueError("expected <section>[.<slot>].<param>=<value>")
    if len(parts) == 3 and parts[1].isdigit():
        return parts[0], int(parts[1]), parts[2], value
    if len(parts) == 2:
        return parts[0], None, parts[1], value
    raise ValueError("expected <section>[.<slot>].<param>=<value>")


class App:
    """Everything the CLI and the UI share. Prints nothing."""

    def __init__(self, cfg=None):
        self.cfg = cfg or Config.load()
        self.catalog = Catalog.for_config(self.cfg)
        self.schema = Schema.for_config(self.cfg, self.catalog)
        self.index = Index(self.cfg, self.catalog)
        self.store = Store(self.cfg)

    def close(self):
        self.index.close()
        self.store.close()

    def lint(self, preset):
        return lint(preset, self.catalog, self.schema, self.index.duplicate_guids(), self.cfg.house_rules)

    def lint_pc(self):
        return lint_pc_map(self.cfg.presets_dir)

    def refresh(self, rebuild=False):
        return self.index.refresh(lambda p: lint(p, self.catalog, self.schema, (), self.cfg.house_rules), rebuild)

    def snapshot_user_presets(self):
        """Record a baseline (first sight) or an external change for every editable preset."""
        return self.store.scan_external(p for p, source in iter_preset_files(self.cfg) if source != "factory")

    def resolve(self, name):
        """A path, or the exact name of an indexed preset."""
        if Path(name).is_file():
            return Path(name)
        self.refresh()
        rows = self.index.db.execute("select path, source from presets where name = ? collate nocase",
                                     (name,)).fetchall()
        library = [r for r in rows if r["source"] != "workspace"]
        if len(library) == 1:                      # a workspace copy never shadows the library preset
            return Path(library[0]["path"])
        if len(rows) == 1:
            return Path(rows[0]["path"])
        if not rows:
            raise UsageError(f"no preset named '{name}'")
        raise UsageError(f"{len(rows)} presets are named '{name}', give the full path")

    def describe(self, preset):
        active = preset.active_sections()
        gear = []
        for kind, guid, sec, idx, el in iter_gear(preset):
            params = {}
            for k, v in el.attrib.items():
                if len(v) > 200:
                    continue
                shown, unit = self.schema.to_display(guid, k, v)
                params[k] = {"stored": v, "shown": shown if shown != float("-inf") else "-inf", "unit": unit}
            gear.append({"section": sec, "slot": idx, "kind": kind, "name": self.catalog.name(guid), "guid": guid,
                         "active": sec in active, "bypass": el.get("Bypass") == "1", "params": params})
        return {"name": preset.name, "path": str(preset.path), "source": self.cfg.source_of(preset.path),
                "format": preset.fmt, "version": preset.version, "chain": preset.chain, "guid": preset.guid,
                "input_db": round(preset.input_db, 2), "output_db": round(preset.output_db, 2),
                "active_sections": sorted(active), "gear": gear}


def _warn_if_amplitube():
    if amplitube_running():
        print("warning: AmpliTube is running. Reload the preset there, or saving from its window"
              " will overwrite this change.", file=sys.stderr)


def _emit(data, as_json, text):
    print(json.dumps(data, ensure_ascii=False, indent=1) if as_json else text)


def _format_changes(changes):
    lines = []
    for c in changes:
        label = f"{c.where} {c.name}".strip()
        lines.append(f"  {c.kind:<12} {label}: {c.a} -> {c.b}")
    return "\n".join(lines) or "  (no change)"


def _apply_fixes(preset, findings, rules, destructive, schema):
    """Apply the fixes of the given rules in memory. Fixes that discard values need destructive=True."""
    changed = False
    for f in findings:
        if f.rule in rules and f.fix and (destructive or is_safe_fix(f)):
            changed = apply_fix(preset, f, schema) or changed
    return changed


def _cmd_lint(app, args):
    target = Path(args.target)
    if args.target.lower() == "pc" or target.suffix.lower() == ".ik":
        ik = target if target.suffix.lower() == ".ik" else app.cfg.presets_dir.parent / "ProgramChangePresetList.ik"
        findings = lint_pc_map(app.cfg.presets_dir, ik)
        report = [{"path": str(ik), "findings": [asdict(f) for f in findings]}]
        lines = [f"{ik.name}: {len(findings)} finding(s)"] + [
            f"  {f.severity:<7} {f.rule} {f.section}.{f.index} {f.param}: {f.message}" for f in findings]
        _emit(report, args.json, "\n".join(lines))
        return 1 if any(f.severity == "error" for f in findings) else 0
    paths = sorted(target.rglob("*.at5p")) if target.is_dir() else [app.resolve(args.target)]
    wanted = {r.strip().upper() for r in args.fix.split(",") if r.strip()} if args.fix else set()
    report, text, has_error = [], [], False
    for path in paths:
        preset, findings = lint_path(path, app.catalog, app.schema, app.index.duplicate_guids(), app.cfg.house_rules)
        entry = {"path": str(path), "findings": [asdict(f) for f in findings]}
        text.append(f"{path.name}: {len(findings)} finding(s)")
        text += [f"  {f.severity:<7} {f.rule} {f.section}{'' if f.index is None else '.' + str(f.index)}"
                 f" {f.param}: {f.message}" for f in findings]
        if preset is not None and wanted:
            before = Preset.from_bytes(preset.to_bytes(), path)
            if _apply_fixes(preset, findings, wanted, args.destructive, app.schema):
                changes = diff(before, preset, app.catalog, active_only=False)
                entry["changes"] = [asdict(c) for c in changes]
                text.append(_format_changes(changes))
                if not args.dry_run:
                    _warn_if_amplitube()
                    try:
                        app.store.save(preset, origin="fix:" + ",".join(sorted(wanted)))
                        entry["saved"] = True
                    except (PermissionError, ConflictError) as e:
                        entry["error"] = str(e)
                        text.append(f"  not saved: {e}")
                findings = lint(preset, app.catalog, app.schema, app.index.duplicate_guids(), app.cfg.house_rules)
        has_error = has_error or any(f.severity == "error" for f in findings)
        report.append(entry)
    if target.is_dir() and target.resolve() == app.cfg.presets_dir.resolve():
        pc_findings = app.lint_pc()
        if pc_findings:
            ik = app.cfg.presets_dir.parent / "ProgramChangePresetList.ik"
            report.append({"path": str(ik), "findings": [asdict(f) for f in pc_findings]})
            text.append(f"{ik.name}: {len(pc_findings)} finding(s)")
            text += [f"  {f.severity:<7} {f.rule} {f.section}.{f.index} {f.param}: {f.message}" for f in pc_findings]
            has_error = has_error or any(f.severity == "error" for f in pc_findings)
    _emit(report, args.json, "\n".join(text))
    return 1 if has_error else 0


def _cmd_set(app, args):
    path = app.resolve(args.preset)
    section, index, name, raw = parse_target(args.assignment)
    preset = Preset.load(path)
    value = parse_value(raw)
    try:
        guid = preset.gear_guid(section, index)
        if app.schema.param(guid, name).get("type") in ("num", "bool01") and not isinstance(value, float):
            raise UsageError(f"{name} takes a number, got '{raw}'")
        preset.set_param(section, index, name, value)
    except KeyError as e:
        raise UsageError(str(e).strip("'\"")) from e
    _warn_if_amplitube()
    app.store.save(preset, origin="cli", note=args.note)
    print(f"{path.name}: {section}{'' if index is None else '.' + str(index)}.{name} = {fmt_value(value)}")
    return 0


def _cmd_restore(app, args):
    path = app.resolve(args.preset)
    matches = [h["sha1"] for h in app.store.history(path) if h["sha1"].startswith(args.sha.lower())]
    if len(set(matches)) != 1:
        raise UsageError(f"{len(set(matches))} versions match '{args.sha}'")
    _warn_if_amplitube()
    app.store.restore(path, matches[0])
    print(f"{path.name}: restored {matches[0][:8]}")
    return 0


def main(argv=None, cfg=None):
    ap = argparse.ArgumentParser(prog="at5core", description="AT5 Tone Lab core")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("index", help="refresh the library index")
    s.add_argument("--rebuild", action="store_true")
    s = sub.add_parser("search", help="search the library")
    s.add_argument("query")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("show", help="describe a preset")
    s.add_argument("preset")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("lint", help="check a preset or a folder")
    s.add_argument("target")
    s.add_argument("--json", action="store_true")
    s.add_argument("--fix", default="", help="comma-separated rule ids, e.g. R03,R04")
    s.add_argument("--destructive", action="store_true", help="also apply fixes that discard values")
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("diff", help="semantic difference between two presets")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("set", help="change one parameter and save")
    s.add_argument("preset")
    s.add_argument("assignment", help="<section>[.<slot>].<param>=<value>")
    s.add_argument("--note", default="")
    s = sub.add_parser("history", help="versions of a preset")
    s.add_argument("preset")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("restore", help="restore an earlier version")
    s.add_argument("preset")
    s.add_argument("sha")
    s = sub.add_parser("fork", help="copy a preset into the library root with a new GUID")
    s.add_argument("preset")
    s.add_argument("--name", default=None)
    s = sub.add_parser("schema", help="parameter schema")
    s.add_argument("--rebuild", action="store_true")
    args = ap.parse_args(argv)

    app = App(cfg)
    try:
        if args.cmd == "index":
            stats = app.refresh(args.rebuild)
            stats["snapshots"] = app.snapshot_user_presets()
            print(json.dumps(stats))
        elif args.cmd == "search":
            app.refresh()
            rows = [{k: r[k] for k in ("name", "source", "chain", "errors", "warnings", "path")}
                    for r in app.index.search(args.query)]
            _emit(rows, args.json, "\n".join(f"{r['name']}  [{r['source']} {r['chain']}]" for r in rows))
        elif args.cmd == "show":
            info = app.describe(Preset.load(app.resolve(args.preset)))
            lines = [f"{info['name']}  {info['chain']}  ({info['source']}, version {info['version']})"]
            lines += [f"  {'' if g['active'] else '(dormant) '}{g['section']}"
                      f"{'' if g['slot'] is None else '.' + str(g['slot'])}  {g['name']}" for g in info["gear"]]
            _emit(info, args.json, "\n".join(lines))
        elif args.cmd == "lint":
            return _cmd_lint(app, args)
        elif args.cmd == "diff":
            changes = diff(Preset.load(app.resolve(args.a)), Preset.load(app.resolve(args.b)), app.catalog)
            _emit([asdict(c) for c in changes], args.json, _format_changes(changes))
        elif args.cmd == "set":
            return _cmd_set(app, args)
        elif args.cmd == "history":
            hist = app.store.history(app.resolve(args.preset))
            _emit(hist, args.json, "\n".join(f"{h['ts']}  {h['sha1'][:8]}  {h['origin']:<14} {h['note']}" for h in hist))
        elif args.cmd == "restore":
            return _cmd_restore(app, args)
        elif args.cmd == "fork":
            print(app.store.fork(app.resolve(args.preset), args.name))
        elif args.cmd == "schema":
            if args.rebuild:
                app.schema = Schema.for_config(app.cfg, app.catalog, rebuild=True)
            print(json.dumps({"gear": len(app.schema.data)}))
        return 0
    except (UsageError, ValueError, PresetError, ConflictError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    finally:
        app.close()


# ----------------------------------------------------------------------------- workbench

class Session:
    """One open preset being edited: undo and redo, pending changes, save through the store."""

    def __init__(self, bench, path):
        self.bench = bench
        self.path = Path(path)
        self.source = bench.cfg.source_of(self.path)
        self._undo, self._redo = [], []
        self.reload()

    def reload(self):
        """Read the file again and drop every unsaved change (after a restore or an external change)."""
        self.preset = Preset.load(self.path)
        self.original = Preset.from_bytes(self.preset.raw, self.path)
        self._undo.clear()
        self._redo.clear()

    @property
    def editable(self):
        return self.preset.editable and self.source != "factory"

    @property
    def dirty(self):
        return self.preset.flat() != self.original.flat()

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    def edit(self, fn):
        """Run fn(preset) as one undoable step and return its result. Nothing is kept if fn raises."""
        if not self.editable:
            raise PermissionError("read-only preset: fork it first")
        before = copy.deepcopy(self.preset.root)
        flat = self.preset.flat()
        try:
            result = fn(self.preset)
        except Exception:
            self.preset.root = before
            raise
        if self.preset.flat() != flat:
            self._undo.append(before)
            self._redo.clear()
        return result

    def undo(self):
        if not self._undo:
            return False
        self._redo.append(self.preset.root)
        self.preset.root = self._undo.pop()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append(self.preset.root)
        self.preset.root = self._redo.pop()
        return True

    def revert(self):
        """Drop every unsaved change, keeping the file as it was loaded."""
        self.preset.root = copy.deepcopy(self.original.root)
        self._undo.clear()
        self._redo.clear()

    def changes(self):
        """Semantic difference between the file as loaded and the edited preset."""
        return diff(self.original, self.preset, self.bench.catalog, active_only=False)

    def findings(self):
        return self.bench.lint(self.preset)

    def save(self, note="", force=False):
        sha = self.bench.store.save(self.preset, origin="ui", note=note, force=force)
        self.original = Preset.from_bytes(self.preset.raw, self.path)
        self._undo.clear()
        self._redo.clear()
        return sha


class Workbench(App):
    """App plus what an interactive front end needs. Still prints nothing and never imports tkinter."""

    def open(self, path):
        """Open a preset for editing, by path or by exact name."""
        return Session(self, self.resolve(str(path)))

    LANES = (("Input", ("StompA1", "StompA2", "StompStereo")),
             ("Path A", ("StompB1", "AmpA", "LoopFxA", "CabA", "RackA")),
             ("Path B", ("StompB2", "AmpB", "LoopFxB", "CabB", "RackB")),
             ("Path C", ("StompB3", "AmpC", "LoopFxC", "CabC", "RackC")),
             ("Master", ("RackDI", "RackMaster")))

    def chain_model(self, preset):
        """The signal chain as lanes of sections of blocks, ready to draw.

        [{'lane': 'Path A', 'sections': [{'section', 'active', 'free', 'blocks': [
            {'section', 'index', 'kind', 'name', 'detail', 'bypass'}]}]}]"""
        active = preset.active_sections()
        lanes = []
        for lane, sections in self.LANES:
            rows = []
            for sec in sections:
                el = preset.root.find(sec)
                if el is None:
                    continue
                entry = {"section": sec, "active": sec in active, "free": 0, "blocks": []}
                if sec in SLOT_SECTIONS:
                    for s in preset.slots(sec):
                        if s.empty:
                            entry["free"] += 1
                            continue
                        entry["blocks"].append({"section": sec, "index": s.index, "kind": "fx",
                                                "name": self.catalog.name(s.guid), "detail": "", "bypass": s.bypassed})
                else:
                    kind = "amp" if sec in AMP_SECTIONS else "cab"
                    guid = preset.gear_guid(sec)
                    params = preset.target(sec)
                    detail = ""
                    if params is not None and kind == "amp":
                        detail = params.get("ToneModelName", "")
                    elif params is not None and norm_guid(guid) == norm_guid(CUSTOM_IR):
                        detail = params.get("CustomIRName", "")
                    entry["blocks"].append({"section": sec, "index": None, "kind": kind,
                                            "name": self.catalog.name(guid), "detail": detail,
                                            "bypass": el.get("Bypass") == "1"})
                rows.append(entry)
            lanes.append({"lane": lane, "sections": rows})
        return lanes

    def param_spec(self, preset, section, index, name):
        """Everything a widget needs to show and edit one parameter.

        'widget' is 'check', 'combo' (with 'choices'), 'slider' (with 'lo', 'hi', and when the factory
        presets use this parameter 'zone' = (p05, p95) and 'median'), 'entry' or 'blob'. Numeric
        parameters carry 'shown' and 'unit' in display units; 'stored' is always the raw text."""
        guid = preset.gear_guid(section, index)
        stored = preset.get_param(section, index, name) or ""
        info = self.schema.param(guid, name)
        scale = self.schema.scale(guid, name)
        label = name.rsplit("_", 1)[0] if section in AMP_SECTIONS and "_" in name else name
        spec = {"name": name, "label": label, "stored": stored, "scale": scale, "unit": "", "widget": "entry",
                "reliable": info.get("n", 0) >= 5}
        if len(stored) > 200:
            spec["widget"] = "blob"
            return spec
        kind = gear_choice(name)
        if kind or scale == "enum":
            choices = sorted(set(info.get("values", [])) | {stored})
            if kind:                                    # every mic or speaker AmpliTube offers, in its own order
                gear = [g.guid for g in self.catalog.by_guid.values() if g.kind == kind]
                if kind == "speaker":
                    gear = [norm_guid(g) for g in gear]           # presets store speakers without dashes
                known = {norm_guid(g) for g in gear}
                choices = gear + [c for c in choices if norm_guid(c) not in known]
            # a GUID choice is shown by its gear name; plain words (RoomType) get no label
            labels = {c: self.catalog.name(c) for c in {*choices, stored} if self.catalog.get(c)}
            spec.update(widget="combo", choices=choices, labels=labels)
            return spec
        if scale == "bool":
            spec["widget"] = "check"
            return spec
        try:
            float(stored)
        except ValueError:
            return spec

        def shown_for(value):
            return self.schema.to_display(guid, name, fmt_value(value))[0]

        floor = -60.0 if scale == "linear_amp" else None         # a linear gain of 0 is minus infinity in dB
        shown, unit = self.schema.to_display(guid, name, stored)
        if floor is not None:
            shown = max(shown, floor)
        spec.update(shown=shown, unit=unit)
        if "min" not in info or "max" not in info:
            return spec
        lo, hi = (0.0, 10.0) if scale == "knob10" else (shown_for(info["min"]), shown_for(info["max"]))
        if floor is not None:
            lo = max(lo, floor)
        lo, hi = min(lo, shown), max(hi, shown)
        if hi <= lo:
            hi = lo + 1.0
        spec.update(widget="slider", lo=lo, hi=hi)
        if "p05" in info:
            spec["zone"] = (max(shown_for(info["p05"]), lo), min(shown_for(info["p95"]), hi))
            spec["median"] = min(max(shown_for(info["median"]), lo), hi)
        return spec

    def mixer_rows(self, preset):
        """Channel strips of the Studio mixer.

        [{'strip': 'Cab1 Mic1', 'prefix': 'Cab1_Mic1', 'active': True, 'fields': {'Level': '-3', ...}}]"""
        studio = preset.root.find("Studio")
        if studio is None:
            return []
        active = preset.active_sections()
        rows = {}
        for key, value in studio.attrib.items():
            m = re.fullmatch(r"(DI|Cab([123])_(?:Mic1|Mic2|Room|Bus))_(\w+)", key)
            if not m:
                continue
            prefix, cab, field = m.groups()
            if prefix not in rows:
                live = True if cab is None else f"Cab{'ABC'[int(cab) - 1]}" in active
                rows[prefix] = {"strip": prefix.replace("_", " "), "prefix": prefix, "active": live, "fields": {}}
            rows[prefix]["fields"][field] = value
        return list(rows.values())

    def preview_edit(self, paths, fn):
        """Apply fn(preset) to an in-memory copy of each file; nothing is written.

        One entry per file that would change or that fails:
        {'path': Path, 'preset': edited Preset or None, 'changes': [Change], 'error': str}"""
        out = []
        for path in paths:
            path = Path(path)
            try:
                before = Preset.load(path)
                after = Preset.from_bytes(before.raw, path)
                fn(after)
            except (PresetError, OSError, KeyError, ValueError) as e:
                out.append({"path": path, "preset": None, "changes": [], "error": str(e).strip("'\"")})
                continue
            changes = diff(before, after, self.catalog, active_only=False)
            if changes:
                out.append({"path": path, "preset": after, "changes": changes, "error": ""})
        return out

    def preview_fix(self, paths, rules, destructive=False):
        """Preview the automatic fixes of the given lint rules on several files."""
        dups = self.index.duplicate_guids()

        def fix(preset):
            findings = lint(preset, self.catalog, self.schema, dups, self.cfg.house_rules)
            _apply_fixes(preset, findings, set(rules), destructive, self.schema)

        return self.preview_edit(paths, fix)

    def commit(self, previews, origin, note=""):
        """Write previewed presets through the store. Returns [(path, '' or the reason it was not written)]."""
        results = []
        for item in previews:
            if item["preset"] is None:
                results.append((item["path"], item["error"]))
                continue
            try:
                self.store.save(item["preset"], origin=origin, note=note)
                results.append((item["path"], ""))
            except (ConflictError, OSError) as e:
                results.append((item["path"], str(e)))
        return results

    def fork_version(self, path, sha, new_name=None):
        """Copy an earlier version of a preset into the library root as a new preset."""
        name = new_name or f"{Path(path).stem} ({sha[:8]})"
        return self.store.fork(path, name, data=self.store.read_version(sha))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
