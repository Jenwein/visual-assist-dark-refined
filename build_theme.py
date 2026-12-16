# -*- coding: utf-8 -*-
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""读取 base/CustomTheme.pkgdef，套用 theme.toml 的颜色，生成可安装的 VSIX。"""
import json
import re
import struct
import sys
import tomllib
import uuid
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
RAW = 1  # CT_RAW：直接给出 RGBA
SECTION = re.compile(
    r'\[\$RootKey\$\\Themes\\\{[^}]+\}\\([^\]]+)\]\s*"Data"=hex:([0-9a-fA-F,\\\s]+)'
)


def read_text(path: Path) -> str:
    data = path.read_bytes()
    if data[:2] == b"\xff\xfe":
        return data.decode("utf-16")
    return data.decode("utf-8-sig")


def parse_category(blob: bytes) -> tuple[bytes, dict]:
    """返回 (分类 GUID 字节, {名字: [背景, 前景]})，每个颜色是 (类型, 4 字节) 或 None。"""
    size, version, count = struct.unpack_from("<III", blob, 0)
    if (size, version, count) != (len(blob), 11, 1):
        raise ValueError(f"无法识别的主题数据头：{(size, version, count)}")
    guid = blob[12:28]
    (n,) = struct.unpack_from("<I", blob, 28)
    pos, colors = 32, {}
    for _ in range(n):
        (length,) = struct.unpack_from("<I", blob, pos)
        pos += 4
        name = blob[pos:pos + length].decode("utf-8")
        pos += length
        pair = []
        for _ in range(2):
            kind = blob[pos]
            pos += 1
            if kind:
                pair.append((kind, blob[pos:pos + 4]))
                pos += 4
            else:
                pair.append(None)
        colors[name] = pair
    if pos != len(blob):
        raise ValueError("主题数据长度不符")
    return guid, colors


def build_category(guid: bytes, colors: dict) -> bytes:
    body = bytearray(guid + struct.pack("<I", len(colors)))
    for name, pair in colors.items():
        raw = name.encode("utf-8")
        body += struct.pack("<I", len(raw)) + raw
        for color in pair:
            body += b"\x00" if color is None else bytes([color[0]]) + color[1]
    return struct.pack("<III", len(body) + 12, 11, 1) + bytes(body)


def parse_color(text: str) -> tuple[int, bytes]:
    if not re.fullmatch(r"#(?:[0-9a-fA-F]{2})?[0-9a-fA-F]{6}", text):
        raise ValueError(f"颜色格式不对：{text}")
    argb = bytes.fromhex(text[1:].rjust(8, "F"))
    return RAW, argb[1:] + argb[:1]


def apply_overrides(categories: dict, overrides: dict) -> int:
    changed = 0
    for category, items in overrides.items():
        if category not in categories:
            raise KeyError(f"基础主题里没有分类：{category}")
        colors = categories[category][1]
        for name, value in items.items():
            spec = {"bg": value} if isinstance(value, str) else value
            if set(spec) - {"bg", "fg"}:
                raise ValueError(f"{category} / {name} 只能写 bg 和 fg")
            pair = list(colors.get(name, [None, None]))
            for index, key in enumerate(("bg", "fg")):
                if key in spec:
                    pair[index] = parse_color(spec[key])
            colors[name] = pair
            changed += 1
    return changed


def render_pkgdef(theme: dict, categories: dict) -> str:
    key = f"$RootKey$\\Themes\\{{{uuid.UUID(theme['theme_guid'])}}}"
    out = [f"[{key}]", f'@="{theme["name"]}"', f'"Name"="{theme["name"]}"',
           f'"FallbackId"="{{{uuid.UUID(theme["fallback_guid"])}}}"', ""]
    for category, (guid, colors) in categories.items():
        out += [f"[{key}\\{category}]",
                '"Data"=hex:' + build_category(guid, colors).hex(","), ""]
    return "\r\n".join(out)


def render_manifest(theme: dict) -> str:
    t = {k: escape(str(v), {'"': "&quot;"}) for k, v in theme.items()}
    targets = "\n".join(
        f'    <InstallationTarget Id="Microsoft.VisualStudio.Community" Version="[18.0,19.0)">\n'
        f"      <ProductArchitecture>{arch}</ProductArchitecture>\n"
        f"    </InstallationTarget>" for arch in ("amd64", "arm64"))
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
  <Metadata>
    <Identity Id="{t['vsix_id']}" Version="{t['version']}" Language="en-US" Publisher="{t['publisher']}" />
    <DisplayName>{t['name']}</DisplayName>
    <Description xml:space="preserve">{t['description']}</Description>
    <License>LICENSE.txt</License>
    <Icon>icon.png</Icon>
    <PreviewImage>icon.png</PreviewImage>
    <Tags>Theme</Tags>
  </Metadata>
  <Installation>
{targets}
  </Installation>
  <Prerequisites>
    <Prerequisite Id="Microsoft.VisualStudio.Component.CoreEditor" Version="[18.0,19.0)" DisplayName="Visual Studio core editor" />
  </Prerequisites>
  <Assets>
    <Asset Type="Microsoft.VisualStudio.VsPackage" Path="CustomTheme.pkgdef" />
  </Assets>
</PackageManifest>
"""


def write_vsix(path: Path, theme: dict, pkgdef: str) -> None:
    vid, ver = theme["vsix_id"], theme["version"]
    core = "Microsoft.VisualStudio.Component.CoreEditor"
    ext_dir = f"[installdir]\\Common7\\IDE\\Extensions\\{uuid.UUID(theme['theme_guid']).hex[:8]}.thm"
    files = {
        "extension.vsixmanifest": render_manifest(theme).encode("utf-8"),
        "CustomTheme.pkgdef": pkgdef.encode("utf-8"),
        "icon.png": (ROOT / "base" / "icon.png").read_bytes(),
        "LICENSE.txt": (ROOT / "base" / "LICENSE.txt").read_bytes(),
    }
    sizes = {"targetDrive": sum(map(len, files.values()))}
    manifest = {
        "id": vid, "version": ver, "type": "Vsix", "vsixId": vid, "extensionDir": ext_dir,
        "files": [{"fileName": f"/{name}", "sha256": None} for name in files],
        "installSizes": sizes, "dependencies": {core: "[18.0,19.0)"},
    }
    catalog = {
        "manifestVersion": "1.1",
        "info": {"id": f"{vid},version={ver}", "manifestType": "Extension"},
        "packages": [
            {"id": f"Component.{vid}", "version": ver, "type": "Component", "extension": True,
             "dependencies": {vid: ver, core: "[18.0,19.0)"},
             "localizedResources": [{"language": "en-US", "title": theme["name"],
                                     "description": theme["description"]}]},
            {"id": vid, "version": ver, "type": "Vsix",
             "payloads": [{"fileName": path.name, "size": sizes["targetDrive"]}],
             "vsixId": vid, "extensionDir": ext_dir, "installSizes": sizes},
        ],
    }
    types = ('<?xml version="1.0" encoding="utf-8"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             + "".join(f'<Default Extension="{e}" ContentType="{c}" />' for e, c in (
                 ("vsixmanifest", "text/xml"), ("pkgdef", "text/plain"), ("png", "image/png"),
                 ("txt", "text/plain"), ("json", "application/json"))) + "</Types>")
    files["manifest.json"] = json.dumps(manifest).encode("utf-8")
    files["catalog.json"] = json.dumps(catalog).encode("utf-8")
    files["[Content_Types].xml"] = types.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    config = tomllib.loads((ROOT / "theme.toml").read_text(encoding="utf-8"))
    theme = config["theme"]
    source = read_text(ROOT / "base" / "CustomTheme.pkgdef")
    categories = {}
    for name, data in SECTION.findall(source):
        blob = bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", data))
        guid, colors = parse_category(blob)
        if build_category(guid, colors) != blob:
            raise ValueError(f"分类 {name} 读写不一致")
        categories[name] = (guid, colors)
    for name in theme["drop_categories"]:
        del categories[name]
    changed = apply_overrides(categories, config["colors"])
    target = ROOT / "dist" / f"VisualAssistDarkRefined-{theme['version']}.vsix"
    write_vsix(target, theme, render_pkgdef(theme, categories))
    print(f"已生成 {target.name}：{len(categories)} 个分类，套用 {changed} 项颜色")


if __name__ == "__main__":
    main()
