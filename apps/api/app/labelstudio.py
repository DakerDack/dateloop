import httpx


class LabelStudioError(Exception):
    def __init__(self, status_code, message, body=None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.body = body or {}


class LabelStudioClient:
    """Minimal public-REST client. Never touches Label Studio's database."""

    def __init__(self, base_url, api_token, timeout=20.0):
        self.base_url = base_url.rstrip("/")
        self.client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": "Token " + api_token},
            timeout=timeout,
            follow_redirects=True,
        )

    def close(self):
        self.client.close()

    def _json(self, response):
        try:
            return response.json()
        except Exception:
            return {"raw": response.text[:500]}

    def _check(self, response, expected=(200,)):
        if response.status_code not in expected:
            raise LabelStudioError(
                response.status_code,
                "Label Studio API error",
                self._json(response),
            )
        return self._json(response)

    def health(self):
        response = self.client.get("/health")
        return response.status_code, self._json(response)

    def list_projects(self):
        data = self._check(self.client.get("/api/projects"))
        if isinstance(data, dict) and "results" in data:
            return data["results"]
        return data

    def create_project(self, title, label_config):
        payload = {"title": title, "label_config": label_config}
        response = self.client.post("/api/projects", json=payload)
        return self._check(response, expected=(200, 201))

    def create_task(self, project_id, data):
        payload = {"project": project_id, "data": data}
        response = self.client.post("/api/tasks/", json=payload)
        if response.status_code in (404, 405):
            response = self.client.post("/api/tasks", json=payload)
        return self._check(response, expected=(200, 201))

    def get_task(self, task_id):
        return self._check(self.client.get("/api/tasks/" + str(task_id)))

    def create_prediction(self, task_id, result, model_version="c03-smoke", score=0.9):
        payload = {
            "task": task_id,
            "model_version": model_version,
            "score": score,
            "result": result,
        }
        response = self.client.post("/api/predictions/", json=payload)
        if response.status_code in (404, 405):
            response = self.client.post("/api/predictions", json=payload)
        return self._check(response, expected=(200, 201))
