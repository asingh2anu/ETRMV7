import os
import json

class PDFMetadataManager:
    def __init__(self, metadata_path="data/pdf_metadata.json"):
        self.metadata_path = metadata_path
        os.makedirs(os.path.dirname(self.metadata_path), exist_ok=True)
        self.metadata = self.load_metadata()

    def load_metadata(self) -> dict:
        if os.path.exists(self.metadata_path):
            with open(self.metadata_path, "r") as f:
                return json.load(f)
        return {}

    def save_metadata(self):
        with open(self.metadata_path, "w") as f:
            json.dump(self.metadata, f, indent=2)

    def set_pdf_config(self, pdf_name: str, template: str, field_group: str = "Top 10", matching_mode: str = "Fuzzy"):
        self.metadata[pdf_name] = {
            "template": template,
            "field_group": field_group,
            "matching_mode": matching_mode
        }
        self.save_metadata()

    def get_pdf_config(self, pdf_name: str) -> dict:
        return self.metadata.get(pdf_name, {
            "template": None,
            "field_group": "Top 10",
            "matching_mode": "Fuzzy"
        })

    def update_field_group(self, pdf_name: str, field_group: str):
        if pdf_name in self.metadata:
            self.metadata[pdf_name]["field_group"] = field_group
            self.save_metadata()

    def update_matching_mode(self, pdf_name: str, matching_mode: str):
        if pdf_name in self.metadata:
            self.metadata[pdf_name]["matching_mode"] = matching_mode
            self.save_metadata()

    def list_all(self) -> dict:
        return self.metadata
