import unittest

from pacmed.api.main import app


class ApiContractTests(unittest.TestCase):
    def test_openapi_exposes_dashboard_routes(self):
        paths = app.openapi()["paths"]
        expected = {
            "/health",
            "/quality",
            "/pipeline/summary",
            "/registry/import-spreadsheet",
            "/registry/import-spreadsheet-content",
            "/registry/rows",
            "/registry/summary",
            "/handovers/convert-document",
            "/handovers/convert-batch",
            "/handovers/rows",
            "/curation/summary",
            "/curation/queues",
            "/curation/documents",
            "/curation/documents/{file_id}",
            "/curation/suggestions",
            "/curation/suggestions/apply",
            "/curation/suggestions/reject",
            "/jobs/scan",
            "/jobs/repair",
            "/jobs/deep-scan",
            "/jobs/ocr-scan",
            "/jobs/document-enrich",
            "/jobs",
            "/patients",
            "/patients/{patient_id}/timeline",
            "/patients/{patient_id}/evidence",
            "/patients/{patient_id}/episodes",
            "/documents/scope/preview",
            "/document-batches",
            "/documents/{file_id}",
            "/documents/clinical-profiles",
            "/documents/{file_id}/clinical-profile",
            "/documents/{file_id}/enrich",
            "/documents/enrich-batch",
            "/assertions",
            "/clinical-facts",
            "/ai-insights",
            "/agent/tasks",
            "/agent/tasks/{task_id}",
            "/agent/chat",
            "/agent/actions",
            "/agent/rollback/{action_id}",
            "/agent/reindex",
            "/agent/recommendations",
            "/clinical-cases",
            "/clinical-cases/reconstruct",
            "/clinical-cases/from-document",
            "/clinical-cases/{case_id}",
            "/clinical-cases/{case_id}/reconstruction-candidates",
            "/clinical-cases/{case_id}/rebuild-evidence",
            "/clinical-cases/{case_id}/summaries",
            "/clinical-cases/{case_id}/summary-runs",
            "/clinical-cases/{case_id}/evidence-audit",
            "/clinical-cases/{case_id}/items",
            "/clinical-cases/{case_id}/evidence",
            "/clinical-cases/{case_id}/summarize",
            "/search/hybrid",
            "/wiki/search",
            "/wiki/rebuild",
            "/exports/fhir",
            "/exports/fhir/document/{file_id}",
            "/exports/handover-rows",
            "/exports/dataset",
            "/exports/deidentified-dataset",
        }
        self.assertTrue(expected.issubset(paths.keys()))


if __name__ == "__main__":
    unittest.main()
