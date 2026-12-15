"""Deterministic demo workflow executor."""
from collections import deque
from backend.providers import generate

def execute_events(nodes, edges, prompt):
    by_id = {n["id"]: n for n in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("Duplicate node IDs")
    parents = {k: [] for k in by_id}
    children = {k: [] for k in by_id}
    for edge in edges:
        a, b = edge["source"], edge["target"]
        if a not in by_id or b not in by_id:
            raise ValueError("Unknown edge endpoint")
        if b in children[a]:
            raise ValueError("Duplicate edge")
        parents[b].append(a)
        children[a].append(b)
    degrees = {k: len(v) for k, v in parents.items()}
    queue = deque(k for k in by_id if degrees[k] == 0)
    order = []
    while queue:
        k = queue.popleft()
        order.append(k)
        for child in children[k]:
            degrees[child] -= 1
            if degrees[child] == 0:
                queue.append(child)
    if len(order) != len(nodes):
        raise ValueError("Workflow contains a cycle")
    outputs = {}
    for k in order:
        incoming = "\n".join(outputs[p] for p in parents[k]) if parents[k] else prompt
        yield {"id": k, "status": "running"}
        output = generate(by_id[k].get('label', k), incoming, by_id[k].get('instructions', ''))
        outputs[k] = output
        yield {"id": k, "status": "completed", "output": output}

def execute(nodes, edges, prompt):
    return [event for event in execute_events(nodes, edges, prompt) if event["status"] == "completed"]
