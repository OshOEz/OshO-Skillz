#!/usr/bin/env python3
"""Optional API keys of the answer engines: typed by the user in a Terminal, kept in the macOS keychain, read
by engines.py only. No command prints a key, takes one as an argument, or runs without a person at the keyboard.

Usage, in a Terminal window (not inside Claude):
  python3 keys.py set <engine>       asks for the key, hidden
  python3 keys.py remove <engine>
  python3 keys.py list               which engines have a key; never the key
Engines: openai, gemini, xai, perplexity, mistral.

One keychain item holds every key. No application is trusted to read it: macOS asks the user at each audit.
Elsewhere than macOS, or to bypass the keychain: the environment variables OSHO_GEO_<ENGINE>_KEY. The usual names
(OPENAI_API_KEY…) are ignored on purpose, so that an audit never spends on a key meant for something else.
Standard library only.
"""
import argparse
import getpass
import json
import os
import subprocess
import sys

PROVIDERS = ("openai", "gemini", "xai", "perplexity", "mistral")
SERVICE = "osho-geo"


def _security(args, text=None):
    return subprocess.run(["security"] + args, input=text, capture_output=True, text=True)


def _variable(provider):
    return "OSHO_GEO_%s_KEY" % provider.upper()


def names(security=_security, environ=os.environ):
    """Engines that have a key, without reading any: the item's comment lists them."""
    found = [p for p in PROVIDERS if environ.get(_variable(p))]
    if sys.platform == "darwin":
        item = security(["find-generic-password", "-s", SERVICE, "-a", SERVICE])
        for line in item.stdout.splitlines() if item.returncode == 0 else []:
            if '"icmt"' in line:
                found += [p for p in PROVIDERS if p in line.partition("=")[2].strip('"').split(",") and p not in found]
    return found


def read(security=_security, environ=os.environ):
    """{engine: key}. macOS asks the user; a refusal raises PermissionError. Never print the result."""
    keys = {}
    stored = sys.platform == "darwin" and security(["find-generic-password", "-s", SERVICE, "-a", SERVICE]).returncode == 0
    if stored:
        item = security(["find-generic-password", "-s", SERVICE, "-a", SERVICE, "-w"])
        if item.returncode != 0:
            raise PermissionError("accès au trousseau refusé")
        raw = item.stdout.strip()
        try:
            keys = json.loads(raw)
        except ValueError:  # the keychain gives some values back in hexadecimal
            keys = json.loads(bytes.fromhex(raw).decode("utf-8"))
    keys.update({p: environ[_variable(p)] for p in PROVIDERS if environ.get(_variable(p))})
    return keys


def store(keys, security=_security):
    """Replaces the item. The keys go through standard input, never through the arguments other programs can see."""
    security(["delete-generic-password", "-s", SERVICE, "-a", SERVICE])
    if not keys:
        return
    command = 'add-generic-password -s %s -a %s -l "osho-geo (cles API)" -j "%s" -T "" -X %s\n' % (
        SERVICE, SERVICE, ",".join(sorted(keys)), json.dumps(keys).encode("utf-8").hex())
    if len(command) > 4000:
        raise SystemExit("clés trop longues pour le trousseau")
    security(["-i"], command)
    if security(["find-generic-password", "-s", SERVICE, "-a", SERVICE]).returncode != 0:
        raise SystemExit("le trousseau a refusé l'enregistrement : les clés sont à ressaisir")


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
    except PermissionError as exc:
        print("%s : rien n'a changé" % exc, file=sys.stderr)
        return 1
    if args.command == "remove":
        keys.pop(args.engine, None)
    else:
        key = ask("Clé API %s (la saisie reste invisible) : " % args.engine).strip()
        if not key or any(c.isspace() or not c.isprintable() for c in key):
            print("clé vide ou mal copiée : rien n'a changé", file=sys.stderr)
            return 1
        keys[args.engine] = key
    store(keys, security)
    print("Clés enregistrées : %s" % (", ".join(sorted(keys)) or "aucune"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
