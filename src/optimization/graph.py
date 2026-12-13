"""Yosys graph features for V5 prompts."""
from collections import Counter, defaultdict
import re

from .v35_support import graph_features


def describe_graph(module):
    """Index signal producers and report representative data-dependency chains."""
    profile = graph_features(module)
    names = {}
    for name, net in sorted(module["netnames"].items()):
        if net.get("hide_name") or not re.fullmatch(r"[A-Za-z_]\w*", name):
            continue
        names.setdefault(tuple(net["bits"]), name)

    cells = module["cells"]
    producers = defaultdict(set)
    consumers = defaultdict(set)
    banks = defaultdict(list)
    rows = {}
    histogram = Counter()
    for key, cell in cells.items():
        kind = cell["type"]
        connections = cell["connections"]
        directions = cell["port_directions"]
        out = [b for port, bits in connections.items() if directions[port] == "output" for b in bits]
        inputs = [b for port, bits in connections.items() if directions[port] == "input" for b in bits]
        for bit in out:
            if isinstance(bit, int):
                producers[bit].add(key)
        for bit in inputs:
            if isinstance(bit, int):
                consumers[bit].add(key)
        loc = cell.get("attributes", {}).get("src", "")
        lineno = re.search(r":(\d+)\.\d+-", loc)
        label = names.get(tuple(out))
        rows[key] = [kind, label, len(out), int(lineno[1]) if lineno else None]
        histogram[kind] += len(out)
        if "ff" in kind and "Q" in connections:
            controls = tuple((pin, tuple(connections[pin])) for pin in connections
                             if pin not in ("D","Q"))
            banks[kind, controls].append((label,len(out)))

    parents = {}
    for key, cell in cells.items():
        if "ff" in cell["type"]:
            parents[key] = set()
            continue
        parents[key] = {
            prod for port, bits in cell["connections"].items()
            if cell["port_directions"][port] == "input"
            for b in bits for prod in producers.get(b, ())
            if prod != key
        }

    paths = {key: (key,) for key in cells}
    # Use bounded propagation. A cycle cannot enter a reported simple path twice.
    for _ in range(min(24, len(cells))):
        updated = {}
        for key, causes in parents.items():
            candidates = (paths[c] + (key,) for c in sorted(causes) if key not in paths[c])
            updated[key] = max(candidates, key=len, default=paths[key])
        if updated == paths:
            break
        paths = updated

    endpoints = []
    for name, port in module["ports"].items():
        if port["direction"] == "output":
            endpoints += [(name, paths[k]) for k in sorted(
                {k for b in port["bits"] for k in producers.get(b, ())})]
    for key, cell in cells.items():
        if "ff" in cell["type"] and "D" in cell["connections"]:
            endpoints += [(rows[key][1] or "register D", paths[k]) for k in sorted(
                {k for b in cell["connections"]["D"] for k in producers.get(b, ())})]
    seen = set()
    chains = []
    for sink, path in sorted(endpoints, key=lambda item: -len(item[1])):
        if (sink,path) in seen:
            continue
        seen.add((sink,path))
        chains.append([sink, [rows[key] for key in path[-8:]]])
        if len(chains) == 5:
            break

    fanout = [(label, len(uses)) for bits,label in names.items()
              for uses in [{c for b in bits for c in consumers.get(b, ())}] if len(uses)>1]
    links = []
    for key, cell in cells.items():
        pins = cell["connections"]
        if "ff" in cell["type"] and "D" in pins and "Q" in pins:
            src = tuple(pins["D"])
            dst = tuple(pins["Q"])
            if len(dst) > 1 and src in names and dst in names:
                width = len(dst)
                links.append([names[src],names[dst],width])
    visible_nets = {name for name, net in module["netnames"].items()
                    if not net.get("hide_name") and re.fullmatch(r"[A-Za-z_]\w*", name)}
    profile.update(
        transfer_edges=sorted(links, key=lambda item:(-item[2],item[0],item[1]))[:16],
        output_bits_by_cell=histogram.most_common(16),
        register_banks=sorted(
            [[kind, sum(w for _,w in regs), [name for name,_ in regs[:8]]]
             for (kind,_),regs in banks.items()], key=lambda entry: -entry[1]
        )[:6],
        cones=chains,
        fanout=sorted(fanout, key=lambda row: (-row[1],row[0]))[:8],
        internal_names=sorted(visible_nets - set(module["ports"])
                              - set(module.get("parameter_default_values", {}))),
    )
    return profile
