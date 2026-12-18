"""In-memory GitHub repository API for private-first bootstrap tests."""

from __future__ import annotations

from copy import deepcopy


class FakeGitHub:
    """In-memory repository API. While private it withholds the controls the plan may
    withhold: security settings and fork approval are refused, and configured rulesets
    are not reported for main."""

    def __init__(self, controls, repo="pb-commits-it/example", private=True, exists=True):
        self.controls = controls
        self.repo = repo
        self.endpoint = f"repos/{repo}"
        self.exists = exists
        self.repository = {"id": 4242, "full_name": repo, "private": private}
        self.stored = {}
        self.rulesets = {}
        self.writes = []
        self.visibility_changes = []
        self.refuse = {}

    def __call__(self, *args, body=None):
        if args == ("auth", "switch", "--hostname", "github.com", "--user", "pb-commits-it"):
            return None
        if args == ("api", "user"):
            return {"login": "pb-commits-it"}
        private = self.repository["private"]
        if "--method" in args:
            method, target = args[2], args[3]
            self.writes.append((method, target))
            if target == "user/repos":
                if self.exists or body["name"] != self.repo.split("/")[1]:
                    raise self.controls.ApiError(422)
                self.exists = True
                self.repository["private"] = body["private"]
                return deepcopy(self.repository)
            if not self.exists:
                raise self.controls.ApiError(404)
            for suffix, status in self.refuse.items():
                security = "security_and_analysis" in body
                if target.endswith(suffix) and (suffix != self.endpoint or security):
                    raise self.controls.ApiError(status)
            if target == self.endpoint and "visibility" in body:
                self.visibility_changes.append(body["visibility"])
                self.repository["private"] = body["visibility"] != "public"
                return None
            if target == self.endpoint:
                if private and "security_and_analysis" in body:
                    raise self.controls.ApiError(422)
                self.stored.setdefault(target, {}).update(deepcopy(body))
                return None
            if target.endswith("fork-pr-contributor-approval") and private:
                raise self.controls.ApiError(422)
            if target.endswith("/rulesets"):
                number = len(self.rulesets) + 1
                self.rulesets[number] = deepcopy(body)
                return {"id": number}
            if "/rulesets/" in target:
                number = int(target.rsplit("/", 1)[1])
                self.rulesets[number] = deepcopy(body)
                return {"id": number}
            self.stored[target] = deepcopy(body)
            return None
        target = args[1]
        if not self.exists:
            raise self.controls.ApiError(404)
        if target == self.endpoint:
            visibility = {"visibility": "private" if private else "public"}
            return deepcopy(self.repository | visibility | self.stored.get(target, {}))
        if target.endswith("/rulesets?per_page=100"):
            return [{"id": number, "name": body["name"]} for number, body in self.rulesets.items()]
        if "/rulesets/" in target:
            return deepcopy(self.rulesets[int(target.rsplit("/", 1)[1])])
        if target.endswith("/rules/branches/main?per_page=100"):
            if private:
                return []
            return [
                {"type": rule["type"], "ruleset_id": number}
                for number, body in self.rulesets.items()
                if body["target"] == "branch"
                for rule in body["rules"]
            ]
        return deepcopy(self.stored[target])
