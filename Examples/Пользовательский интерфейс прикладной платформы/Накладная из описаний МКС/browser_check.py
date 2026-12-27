"""Опыт 44. Прогон интерфейса в отдельном временном профиле Chrome, Chromium или Edge."""
import argparse
import html
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
CASES = {
    "flow": (1040, 940),
    "lesson": (1040, 940),
    "settings": (800, 980),
    "trace": (940, 1090),
    "mobile": (540, 1290),  # сценарий ограничивает ширину самой формы до 320 пикселей
    "demo": (1040, 940),
}


def find_browser():
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "chrome", "msedge"):
        path = shutil.which(name)
        if path:
            return Path(path)
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if key in os.environ:
            for relative in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
                path = Path(os.environ[key]) / relative
                if path.is_file():
                    return path
    for location in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                     "/Applications/Chromium.app/Contents/MacOS/Chromium",
                     "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
        path = Path(location)
        if path.is_file():
            return path
    raise SystemExit("Укажите путь к Chrome, Chromium или Edge через --browser.")


def check(browser, name):
    width, height = CASES[name]
    page = (HERE / "Накладная.html").read_text(encoding="utf-8")
    script = (HERE / "scenarios.js").read_text(encoding="utf-8")
    if page.count("</body>") != 1:
        raise ValueError("Не найдено окончание страницы")
    test = page.replace("</body>", f'<script>const CASE="{name}";\n{script}</script></body>')
    with tempfile.TemporaryDirectory(prefix="invoice-", ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        target = folder / "test.html"
        target.write_text(test, encoding="utf-8")
        args = [
            str(browser), "--headless=new", "--disable-gpu", "--no-first-run",
            "--no-default-browser-check", "--disable-background-networking", "--disable-sync",
            "--disable-extensions", "--disable-component-update", "--disable-crash-reporter",
            "--no-pings", "--user-data-dir=" + str(folder / "profile"),
            f"--window-size={width},{height}", "--force-device-scale-factor=1",
            "--dump-dom", target.as_uri() + ("#demo" if name == "demo" else ""),
        ]
        result = subprocess.run(args, capture_output=True, timeout=45,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        dom = result.stdout.decode("utf-8", "replace")
        found = re.search(r'<output id="qa"[^>]*>(.*?)</output>', dom, re.S)
        status = html.unescape(found[1]) if found else "Нет ответа от сценария"
        if result.returncode or not status.startswith("OK"):
            raise SystemExit(f"{name} — {status}\n{result.stderr.decode('utf-8', 'replace')[-800:]}")
        print(name, status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", type=Path, help="Путь к исполняемому файлу браузера")
    parser.add_argument("--case", choices=CASES, help="По умолчанию выполняются все проверки")
    options = parser.parse_args()
    executable = options.browser or find_browser()
    for scenario in ([options.case] if options.case else CASES):
        check(executable, scenario)
