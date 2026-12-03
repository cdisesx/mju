"""Test-only in-memory node store. It never imports or calls a real LibTV adapter."""
import copy


class UnknownWriteResult(Exception):
    def __init__(self, idempotency_key):
        super().__init__("write result unknown; query before retry")
        self.idempotency_key = idempotency_key


class FakeNodeStore:
    def __init__(self):
        self.nodes = {}
        self.requests = {}
        self.tasks = {}

    def create_node(self, spec, *, idempotency_key, write_authorized, fail_after_write=False):
        if not write_authorized:
            raise PermissionError("external write authorization required")
        if idempotency_key in self.requests:
            return copy.deepcopy(self.requests[idempotency_key])
        node_id = spec["id"]
        if node_id in self.nodes:
            raise ValueError("node already exists")
        for key in ("id", "x", "y", "width", "height"):
            if key not in spec:
                raise ValueError(f"missing {key}")
        receipt = {"status": "written", "external_refs": [node_id], "idempotency_key": idempotency_key}
        self.nodes[node_id] = copy.deepcopy(spec)
        self.requests[idempotency_key] = receipt
        if fail_after_write:
            raise UnknownWriteResult(idempotency_key)
        return copy.deepcopy(receipt)

    def update_node(self, node_id, patch, *, idempotency_key, write_authorized):
        if not write_authorized:
            raise PermissionError("external write authorization required")
        if idempotency_key in self.requests:
            return copy.deepcopy(self.requests[idempotency_key])
        if node_id not in self.nodes:
            raise KeyError(node_id)
        if "x" in patch or "y" in patch:
            raise ValueError("this fake contract treats coordinates as create-only")
        self.nodes[node_id].update(copy.deepcopy(patch))
        receipt = {"status": "written", "external_refs": [node_id], "idempotency_key": idempotency_key}
        self.requests[idempotency_key] = receipt
        return copy.deepcopy(receipt)

    def recover(self, idempotency_key):
        return copy.deepcopy(self.requests.get(idempotency_key, {"status": "unknown", "external_refs": []}))

    def generate(self, node_ids, authorization):
        if set(node_ids) != set(authorization["approved_node_ids"]):
            raise PermissionError("generation batch differs from approval")
        if len(node_ids) > authorization["max_tasks"]:
            raise PermissionError("generation task limit exceeded")
        task_id = authorization["batch_id"]
        self.tasks[task_id] = {"status": "waiting", "node_ids": list(node_ids), "model": authorization["model"]}
        return copy.deepcopy(self.tasks[task_id])

    def read_node(self, node_id):
        return copy.deepcopy(self.nodes[node_id])
