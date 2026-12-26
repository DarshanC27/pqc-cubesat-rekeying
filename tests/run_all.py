"""Run every test, print how many passed, failed and were skipped, and save that."""
import io, platform, sys, time, unittest
from pathlib import Path
import cryptography
from cryptography.hazmat.backends.openssl import backend

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


class Result(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.lines, self.bad, self.began = [], set(), {}

    def startTest(self, test):
        super().startTest(test)
        self.began[test.id()] = time.perf_counter()

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err:
            self.bad.add(test.id())

    def note(self, test, word):
        self.lines.append(f"{word:7} {test.id()} ({time.perf_counter() - self.began[test.id()]:.1f} s)")

    def addSuccess(self, test):
        super().addSuccess(test)
        self.note(test, "passed")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.bad.add(test.id())

    def addError(self, test, err):
        super().addError(test, err)
        self.bad.add(test.id())

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.note(test, "skipped")

    def stopTest(self, test):
        if test.id() in self.bad:
            self.note(test, "FAILED")
        super().stopTest(test)


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "results/tests.txt"
    began, details = time.time(), io.StringIO()
    r = unittest.TextTestRunner(stream=details, resultclass=Result, verbosity=0).run(unittest.defaultTestLoader.discover(HERE))
    failed = len(r.bad) if r.testsRun else 1               # no tests at all is a failure too
    skipped = len(r.skipped)
    passed = max(0, r.testsRun - failed - skipped)
    about = f"{time.strftime('%Y-%m-%d')}, Python {platform.python_version()}, cryptography {cryptography.__version__}, {backend.openssl_version_text()}"
    text = f"{passed} passed, {failed} failed, {skipped} skipped\n{about}\n\n" + "\n".join(r.lines) + "\n"
    if failed or r.errors:
        text += "\n" + details.getvalue()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    print(f"{passed} passed, {failed} failed, {skipped} skipped in {time.time() - began:.0f} s")
    sys.exit(bool(failed or r.errors))
