"""Console-free Windows launcher. Detailed operational activity stays in the app."""
from datetime import datetime
from pathlib import Path
import traceback


def report_startup_failure(error):
    from ctypes import windll

    root = Path(__file__).resolve().parent
    log = root / 'logs' / 'career_ops_startup.log'
    detail = 'Check the project installation and try again.'
    try:
        log.parent.mkdir(exist_ok=True)
        with log.open('a', encoding='utf-8') as stream:
            # Do not log exception values, local variables, or source text;
            # they can contain credentials or private settings.
            stream.write(f'{datetime.now().isoformat(timespec="seconds")} {type(error).__name__}\n')
            for frame in traceback.extract_tb(error.__traceback__):
                stream.write(f'  {Path(frame.filename).name}:{frame.lineno} ({frame.name})\n')
        detail += f'\n\nStartup log: {log}'
    except OSError:
        pass
    windll.user32.MessageBoxW(None, detail, 'Career-Ops could not start', 0x10)


if __name__ == '__main__':
    try:
        from career_ops import main
        code = main()
    except Exception as error:
        report_startup_failure(error)
        code = 1
    raise SystemExit(code)
