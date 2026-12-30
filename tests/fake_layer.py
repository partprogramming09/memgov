"""Capa falsa sin Wine: hace de prueba y reserva memoria de verdad. El modo viene en FAKE_MODE."""
import json
import mmap
import os
import sys
import time

probe, folder, size = sys.argv[3], sys.argv[4][2:].replace("\\", "/"), int(sys.argv[5]) << 20
mode, turn = os.environ["FAKE_MODE"], 0

if mode == "orphan" and os.fork():
    # el lanzador se va antes que la prueba
    os._exit(0)


if mode == "stuck":
    time.sleep(60)
if mode == "alone":
    # como el Wine que se cuelga si dos programas arrancan a la vez
    try:
        os.mkdir(os.environ["FAKE_OPENING"])
    except FileExistsError:
        os._exit(9)
    time.sleep(0.3)
    os.rmdir(os.environ["FAKE_OPENING"])


def send(step, wait=True, **fields):
    global turn
    if mode == "slow":
        time.sleep(0.8)
    with open(f"{folder}/out.jsonl", "a") as f:
        f.write("basura\n" if mode == "garbage" and step == "filled" else json.dumps({"v": 1, "probe": probe, "step": step, **fields}) + "\n")
    turn += wait
    while wait and not os.path.exists(f"{folder}/go{turn}"):
        time.sleep(0.01)


send("empty")
block = mmap.mmap(-1, size)
for at in range(0, size, 1 << 20):
    block[at:at + (1 << 20)] = os.urandom(1 << 20)
if mode == "crash":
    os._exit(9)
if mode == "hang":
    time.sleep(60)
send("filled")
if mode != "keeps":
    block.close()
send("released", hr=0)
send("restored", False, hr=0, count=4, answered=0 if mode == "silent" else 4, changed=2 if mode == "lies" else 0, damaged=0)
send("done", False, wine="11.0")
