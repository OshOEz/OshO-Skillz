#!/usr/bin/env python3
"""Optional API keys of the answer engines: typed by the user in a Terminal, kept in the macOS keychain, read
by engines.py only. No command prints a key or takes one as an argument; `set` and `remove` need a terminal.

Usage, in a Terminal window (not inside Claude):
  python3 keys.py set <engine>       asks for the key, hidden
  python3 keys.py remove <engine>
  python3 keys.py list               which engines have a key; never the key
Engines: openai, gemini, xai, perplexity, mistral, and openrouter, which stands in for the first four.

One keychain item holds every key. No application is trusted to read it: macOS asks the user at each audit.
Elsewhere than macOS, or to bypass the keychain: the environment variables OSHO_GEO_<ENGINE>_KEY, which any command
started from the same shell can read, the model's included. The usual names
(OPENAI_API_KEY…) are ignored on purpose, so that an audit never spends on a key meant for something else.
Standard library only.
"""
import argparse
import getpass
import json
import os
import subprocess
import sys

PROVIDERS = ("openai", "gemini", "xai", "perplexity", "mistral", "openrouter")
SERVICE = "osho-geo"


def _security(args, text=None):
    return subprocess.run(["security"] + args, input=text, capture_output=True, text=True)


def _variable(provider):
    return "OSHO_GEO_%s_KEY" % provider.upper()


class Damaged(PermissionError):
    """The item is there but does not hold keys."""


def _usable(key):
    """A key goes into an HTTP header: anything else in it would come back in an error message."""
    return isinstance(key, str) and bool(key) and key.isascii() and key.isprintable() and not any(c.isspace() for c in key)


def from_environment(environ=os.environ):
    found = {p: environ.get(_variable(p), "").strip() for p in PROVIDERS}
    return {p: key for p, key in found.items() if _usable(key)}


def _listed(security):
    """Engines named in the comment of the item, read without asking for the keys; None without an item."""
    if sys.platform != "darwin":
        return None
    item = security(["find-generic-password", "-s", SERVICE, "-a", SERVICE])
    if item.returncode != 0:
        return None
    comment = next((line for line in item.stdout.splitlines() if '"icmt"' in line), "")
    return [p for p in PROVIDERS if p in comment.partition("=")[2].strip('"').split(",")]


def names(security=_security, environ=os.environ):
    """Engines that have a key, without reading any."""
    given = from_environment(environ)
    return [p for p in PROVIDERS if p in given or p in (_listed(security) or [])]


def read(security=_security, environ=os.environ):
    """{engine: key}. macOS asks the user; a refusal raises PermissionError. Never print the result."""
    keys = {}
    if _listed(security) is not None:
        item = security(["find-generic-password", "-s", SERVICE, "-a", SERVICE, "-w"])
        if item.returncode != 0:
            raise PermissionError("accès au trousseau refusé")
        raw = item.stdout.strip()
        try:
            try:
                keys = json.loads(raw)
            except ValueError:  # the keychain gives some values back in hexadecimal
                keys = json.loads(bytes.fromhex(raw).decode("utf-8"))
        except ValueError:
            keys = None
        if not isinstance(keys, dict) or not all(_usable(key) for key in keys.values()):
            raise Damaged("élément du trousseau illisible")  # from None: never show what it holds
    return dict(keys, **from_environment(environ))


def store(keys, security=_security, before=None):
    """Replaces the item, and checks it. The keys go through standard input, never through the arguments other
    programs can see. `before`: the keys to put back if the new item is refused."""
    def add(content):
        security(["-i"], 'add-generic-password -s %s -a %s -l "osho-geo (cles API)" -j "%s" -T "" -X %s\n' % (
            SERVICE, SERVICE, ",".join(sorted(content)), json.dumps(content).encode("utf-8").hex()))
        return sorted(_listed(security) or []) == sorted(content)

    if len(json.dumps(keys)) > 1800:  # the line given to `security -i` has a limit of its own
        raise SystemExit("clés trop longues pour le trousseau : rien n'a changé")
    if _listed(security) is not None:
        if security(["delete-generic-password", "-s", SERVICE, "-a", SERVICE]).returncode != 0 or _listed(security) is not None:
            raise SystemExit("le trousseau a refusé la modification : rien n'a changé")
    if keys and not add(keys):
        back = bool(before) and add(before)
        raise SystemExit("le trousseau a refusé l'enregistrement : %s" % (
            "rien n'a changé" if back or not before else "les clés sont à ressaisir"))


def main(argv=None, security=_security, ask=getpass.getpass, interactive=None):
    p = argparse.ArgumentParser(prog="keys.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    for command in ("set", "remove"):
        sub.add_parser(command).add_argument("engine", choices=PROVIDERS)
    sub.add_parser("list")
    args = p.parse_args(argv)
    if args.command == "list":
        print("Clés enregistrées : %s" % (", ".join(names(security)) or "aucune"))
        return 0
    if not (sys.stdin.isatty() if interactive is None else interactive):
        print("À lancer par vous-même dans une fenêtre Terminal, pas depuis Claude : la clé ne doit passer par aucun modèle.",
              file=sys.stderr)
        return 2
    if sys.platform != "darwin":
        print("Pas de trousseau ici : définissez la variable %s dans votre shell." % _variable(args.engine), file=sys.stderr)
        return 2
    try:
        keys = read(security, {})
    except Damaged as exc:
        print("%s : il est remplacé" % exc, file=sys.stderr)
        keys = {}
    except PermissionError as exc:
        print("%s : rien n'a changé" % exc, file=sys.stderr)
        return 1
    before = dict(keys)
    if args.command == "remove":
        keys.pop(args.engine, None)
    else:
        key = ask("Clé API %s (la saisie reste invisible) : " % args.engine).strip()
        if not _usable(key):
            print("clé vide ou mal copiée : rien n'a changé", file=sys.stderr)
            return 1
        keys[args.engine] = key
    store(keys, security, before)
    print("Clés enregistrées : %s" % (", ".join(sorted(keys)) or "aucune"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
