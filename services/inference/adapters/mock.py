"""Mock adapter used by the demo until B's native model package is wired.

Every result is explicitly marked `simulated=True`; demo scripts and reports
must not present these numbers as model performance.
"""

from .base import AdapterResult, InferenceAdapter


class MockAdapter(InferenceAdapter):
    backend = "mock"

    def load(self) -> None:
        return None

    @property
    def is_ready(self) -> bool:
        return True

    def predict(self, image) -> AdapterResult:
        width, height = image.size
        return AdapterResult(
            detections=[
                {
                    "box": {
                        "x1": width * 0.1,
                        "y1": height * 0.1,
                        "x2": width * 0.9,
                        "y2": height * 0.3,
                        "label": "date_region",
                    },
                    "label": "date_region",
                    "score": 0.90,
                }
            ],
            ocr=[
                {
                    "box_index": 0,
                    "text": "2026.11.04",
                    "normalized_text": "2026-11-04",
                    "score": 0.90,
                }
            ],
            normalized_date="2026-11-04",
            date_format="YYYY.MM.DD",
            parse_status="success",
            warnings=[],
            simulated=True,
            preprocess_version="mock-v1",
            postprocess_version="mock-v1",
        )
