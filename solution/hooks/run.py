import os
import sys

sys.dont_write_bytecode = True


def main():
    if sys.version_info < (3, 9):
        return
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from nsit.handlers import main as handle_hook

    handle_hook(sys.argv[1:])


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        pass
    sys.exit(0)
