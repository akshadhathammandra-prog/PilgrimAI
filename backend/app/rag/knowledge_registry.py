import json
import logging
from pathlib import Path
from typing import Dict, Any, List, Optional, Set

from app.rag.config import settings
from app.rag.loader import TempleDatasetLoader
from app.rag.utils import format_temple_name
from app.rag.category_registry import category_registry, CategoryRegistry

logger = logging.getLogger(__name__)

class KnowledgeRegistry:
    """
    In-memory knowledge structure index over the 20 temples and ~21 JSON categories.
    Provides instant deterministic lookups for available files, parent IDs, complete parents,
    and category mappings without modifying source data or rebuilding indexes.
    """

    def __init__(
        self,
        dataset_dir: Optional[str] = None,
        parent_store_path: Optional[str] = None,
        registry: Optional[CategoryRegistry] = None
    ):
        self.dataset_dir = Path(dataset_dir or settings.DATASET_DIR)
        self.parent_store_path = Path(parent_store_path or (Path(settings.QDRANT_DIR) / "parent_store.json"))
        self.category_registry = registry or category_registry
        self.loader = TempleDatasetLoader(dataset_dir=str(self.dataset_dir))

        self._temple_folders: Dict[str, Path] = {}
        self._temple_categories: Dict[str, Set[str]] = {}
        self._temple_files: Dict[str, Dict[str, List[str]]] = {}
        self._parent_store: Dict[str, str] = {}
        self._initialized = False

        self._discover_and_index()

    def _discover_and_index(self):
        """Discovers all temple directories and indexes category/file mappings."""
        folders = self.loader.discover_temple_folders()
        for f in folders:
            canonical_name = format_temple_name(f.name)
            self._temple_folders[canonical_name] = f
            self._temple_categories[canonical_name] = set()
            self._temple_files[canonical_name] = {}

            # Discover all json files present in this temple directory
            for json_file in f.glob("*.json"):
                rel_path = f"{f.name.lower()}/{json_file.name}"
                stem = json_file.stem.lower()

                # Match stem with registered categories
                matched_cat = stem
                if stem == "elderly_ppl":
                    matched_cat = "wheelchair"
                elif stem == "emergency_nos":
                    matched_cat = "emergency_contacts"

                self._temple_categories[canonical_name].add(matched_cat)
                if matched_cat not in self._temple_files[canonical_name]:
                    self._temple_files[canonical_name][matched_cat] = []
                self._temple_files[canonical_name][matched_cat].append(rel_path)

        # Load parent store if available
        if self.parent_store_path.exists():
            try:
                with open(self.parent_store_path, "r", encoding="utf-8") as f:
                    self._parent_store = json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load parent_store from {self.parent_store_path}: {e}")

        self._initialized = True

    def get_temples(self) -> List[str]:
        """Returns list of all discovered canonical temple names (alphabetically sorted)."""
        return sorted(list(self._temple_folders.keys()))

    def get_temple_folder(self, temple: str) -> Optional[Path]:
        """Retrieves Path object for a canonical temple."""
        return self._temple_folders.get(temple)

    def get_categories(self) -> List[str]:
        """Returns all registered category keys."""
        return [c.key for c in self.category_registry.all_categories()]

    def get_categories_for_temple(self, temple: str) -> List[str]:
        """Returns list of categories available for the given temple."""
        cats = self._temple_categories.get(temple, set())
        return sorted(list(cats))

    def has_category(self, temple: str, category: str) -> bool:
        """Returns True if the temple has recorded files/data for the category."""
        return category in self._temple_categories.get(temple, set())

    def get_source_files(self, temple: str, category: str) -> List[str]:
        """Returns list of relative source file paths for a temple and category."""
        temple_file_map = self._temple_files.get(temple, {})
        if category in temple_file_map:
            return temple_file_map[category]

        # Check candidate files from registry as fallback
        folder = self.get_temple_folder(temple)
        if not folder:
            return []

        cat_meta = self.category_registry.get_category(category)
        if not cat_meta:
            return []

        found = []
        for cand in cat_meta.candidate_files:
            p = folder / cand
            if p.exists():
                found.append(f"{folder.name.lower()}/{cand}")
        return found

    def get_all_temples_with_category(self, category: str) -> List[str]:
        """Returns list of temples that have data for the specified category."""
        matching = []
        for temple in self.get_temples():
            if self.has_category(temple, category):
                matching.append(temple)
        return matching

    def get_complete_parent(self, temple: str, category: str) -> Optional[str]:
        """
        Retrieves the unified complete parent text from parent_store if indexed.
        Checks canonical complete parent ID conventions.
        """
        clean_temple = temple.lower().replace(" ", "_")
        clean_cat = category.lower().replace(" ", "_")
        
        # Check standard complete parent ID format
        primary_id = f"parent_{clean_temple}_{clean_cat}_complete"
        if primary_id in self._parent_store:
            return self._parent_store[primary_id]

        # Check alternate alias IDs (e.g. wheelchair -> elderly_ppl)
        if category == "wheelchair":
            alt_id = f"parent_{clean_temple}_elderly_ppl_complete"
            if alt_id in self._parent_store:
                return self._parent_store[alt_id]
        elif category == "emergency_contacts":
            alt_id = f"parent_{clean_temple}_emergency_nos_complete"
            if alt_id in self._parent_store:
                return self._parent_store[alt_id]

        return None

    def get_temple_raw_data(self, temple: str, category: str) -> Optional[Any]:
        """
        Reads source JSON data for a temple and category directly from disk.
        Read-only operation.
        """
        folder = self.get_temple_folder(temple)
        if not folder:
            return None

        cat_meta = self.category_registry.get_category(category)
        candidates = cat_meta.candidate_files if cat_meta else [f"{category}.json"]

        for cand in candidates:
            file_path = folder / cand
            if file_path.exists():
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        return json.load(f)
                except Exception as e:
                    logger.warning(f"Error reading {file_path}: {e}")
        return None

knowledge_registry = KnowledgeRegistry()
