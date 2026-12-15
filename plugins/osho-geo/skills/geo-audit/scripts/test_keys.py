"""Checks that keys are stored and read without ever being printed or passed as an argument. Fake keychain."""
import contextlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import keys  # noqa: E402

SECRET = "sk-test-0123456789"


class Keychain:
    """`security`, in memory. Records every argument list, as other programs would see them."""
    def __init__(self, refuse=False):
        self.item, self.seen, self.refuse = None, [], refuse

    def __call__(self, args, text=None):
        self.seen.append(args)
        done = lambda code, out="": subprocess.CompletedProcess(args, code, out, "")  # noqa: E731
        if args[0] == "-i":
            self.item = (re.search(r'-j "([^"]*)"', text).group(1), re.search(r"-X (\w+)", text).group(1))
            assert '-T ""' in text, "no application may read the item without the user"
            return done(0)
        if args[0] == "delete-generic-password":
            self.item = None
            return done(0)
        if not self.item:
            return done(44)
        if args[-1] == "-w":
            return done(128) if self.refuse else done(0, bytes.fromhex(self.item[1]).decode() + "\n")
        return done(0, 'attributes:\n    "icmt"<blob>="%s"\n' % self.item[0])


def call(chain, *argv, typed=SECRET, interactive=True):
    out = io.StringIO()
    platform, sys.platform = sys.platform, "darwin"
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = keys.main(list(argv), security=chain, ask=lambda prompt: typed, interactive=interactive)
        return code, out.getvalue(), keys.names(chain, {}), (keys.read(chain, {}) if not chain.refuse else None)
    finally:
        sys.platform = platform


def test_set_list_remove():
    chain = Keychain()
    code, out, names, stored = call(chain, "set", "gemini")
    assert code == 0 and names == ["gemini"] and stored == {"gemini": SECRET}, (code, names, stored)
    code, out2, names, stored = call(chain, "set", "openai", typed="sk-autre")
    assert names == ["openai", "gemini"] and stored == {"gemini": SECRET, "openai": "sk-autre"}, (names, stored)
    code, out3, names, stored = call(chain, "remove", "gemini")
    assert names == ["openai"] and stored == {"openai": "sk-autre"}, (names, stored)
    _, out4, _, _ = call(chain, "list")
    assert "openai" in out4
    everything = out + out2 + out3 + out4 + json.dumps(chain.seen)
    assert SECRET not in everything and "sk-autre" not in everything and SECRET.encode().hex() not in everything


def test_not_from_claude():
    """Without a keyboard nothing is asked nor stored."""
    chain = Keychain()
    code, out, names, _ = call(chain, "set", "gemini", interactive=False)
    assert code == 2 and "Terminal" in out and names == [], (code, out)


def test_bad_paste_changes_nothing():
    chain = Keychain()
    call(chain, "set", "gemini")
    code, _, _, stored = call(chain, "set", "gemini", typed="deux mots")
    assert code == 1 and stored == {"gemini": SECRET}


def test_refusal_keeps_the_keys():
    chain = Keychain()
    call(chain, "set", "gemini")
    chain.refuse = True
    before = chain.item
    code, out, names, _ = call(chain, "set", "openai")
    assert code == 1 and chain.item == before and names == ["gemini"], (code, out)


def test_only_our_variables():
    environ = {"OPENAI_API_KEY": "autre-usage", "OSHO_GEO_XAI_KEY": "xai-1"}
    empty = Keychain()
    assert keys.names(empty, environ) == ["xai"] and keys.read(empty, environ) == {"xai": "xai-1"}


if __name__ == "__main__":
    failed = 0
    for name, test in [(k, v) for k, v in list(globals().items()) if k.startswith("test_") and callable(v)]:
        try:
            test()
        except Exception as exc:
            failed += 1
            print("FAIL %s: %r" % (name, exc))
    if failed:
        sys.exit(1)
    print("OK")
