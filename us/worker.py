"""Child process for GUI tasks, including breeding jobs."""
import sys

def run():
    from app_paths import initialize
    initialize()
    from worker_control import enter
    enter()
    from pathlib import Path
    sys.path.append(str(Path(__file__).resolve().parents[1]))
    import main
    main.main()


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('Use run.py jp or run.py us to start Shiny Pilot.')
    sys.stdout = sys.stderr = open(sys.argv.pop(1), 'w', encoding='utf-8', buffering=1)
    run()
