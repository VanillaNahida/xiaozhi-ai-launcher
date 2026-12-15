"""Build a small source-only archive from an explicit list of distributable files."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ("app", "updates", "docs", "tests", "packaging")
FILES = ("main.py", "Start.bat", "VERSION", "requirements.txt", "LICENSE", "README.md",
         "app/assets/devicon-LICENSE.txt",
         "app/assets/mysql.svg", "app/assets/redis.svg", "app/assets/vuejs.svg", "app/assets/java.svg",
         "app/assets/xiaozhi-logo.png", "app/assets/xiaozhi-logo.ico", "XiaozhiDesktop.exe",
         "packaging/Launcher.cs", "packaging/build_launcher.ps1",
         "version.json", "scripts/init_config_pyside6.py", "scripts/mysql_config_tool.py",
         "scripts/requirements.txt", "scripts/assets/server_secret_config.gif")


def build():
    version = (ROOT / "VERSION").read_text(encoding="utf8").strip()
    target = ROOT / "dist" / f"XiaozhiDesktop-{version}-source.zip"
    target.parent.mkdir(exist_ok=True)
    paths = [ROOT / item for item in FILES]
    paths.extend(sorted((ROOT / "app/assets/fonts").glob("*.ttf")))
    paths.extend(ROOT / "app/assets/fonts" / name for name in ("MiSans-License.pdf", "JetBrainsMono-OFL.txt"))
    for folder in DIRECTORIES:
        paths.extend(sorted(path for path in (ROOT / folder).rglob("*")
                            if path.suffix in (".py", ".md") and path.is_file()))
    with ZipFile(target, "w", compression=ZIP_DEFLATED) as package:
        for path in paths:
            package.write(path, path.relative_to(ROOT))
    with ZipFile(target) as package:
        invalid = package.testzip()
        if invalid:
            raise ValueError(invalid)
    return target


if __name__ == "__main__":
    print(build())
