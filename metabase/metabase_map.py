"""
Map Metabase entities between export and import operations
"""

import logging
import os
from datetime import datetime
from typing import Dict

from api.app.utils.metabase.enums import MetabaseEntityStatus
from api.app.utils.metabase_export_import_mappers import MetabaseExportImportMappers
from api.app.utils.settings import Settings


class MetabaseMapService:
    """
    Map Metabase entities between export and import operations
    """
    
    def __init__(self):
        self.mappers = MetabaseExportImportMappers()
    
    def _create_entity_id_mapping(self, export_result: Dict, import_result: Dict) -> Dict: 
        """
        Create mapping between source and target entity IDs
        
        Note: Entity IDs are unique and persistent in Metabase. They don't change during import.
        This mapping tracks which items were successfully imported and their status.
        """
        try:
            mapping = {}
            
            # Extract entity IDs from export and import results
            # export_items is a list of items from the exported collection
            export_items_list = export_result.get("exported_items", {}).get("items", [])
            import_items = import_result.get("imported_items", {})
            
            # Iterate through the list of exported items (limit logging)
            log_limit = Settings.metabase_log_item_limit
            logged = 0
            for item in export_items_list:
                item_data = item.get("data", {})
                entity_id = item_data.get("id")
                item_type = item.get("type", "unknown")
                
                if entity_id:
                    # Check if this entity was successfully imported
                    if str(entity_id) in import_items:
                        # Entity ID remains the same, just track the import status
                        mapping[str(entity_id)] = {
                            "status": MetabaseEntityStatus.IMPORTED.value,
                            "entity_id": str(entity_id),  # Same as source
                            "imported_at": import_items[str(entity_id)].get("imported_at"),
                            "item_type": item_type
                        }
                        if logged < log_limit:
                            logging.debug(f"Entity ID {entity_id} successfully imported")
                            logged += 1
                    else:
                        # Track failed imports
                        mapping[str(entity_id)] = {
                            "status": MetabaseEntityStatus.FAILED.value,
                            "entity_id": str(entity_id),
                            "error": "Not found in import results"
                        }
                        logging.warning(f"Entity ID {entity_id} import failed")
            
            logging.info(f"Created entity ID mapping with {len(mapping)} entries (showing up to {Settings.metabase_log_item_limit} debug lines)")
            return mapping
            
        except Exception as e:
            logging.error(f"Error creating entity ID mapping: {e}")
            return {}
    

    def _save_yaml_to_logs_temp(self, file_content: bytes) -> str:
        """Save YAML content to logs/temp directory"""
        try:
            # Create logs/temp directory if it doesn't exist
            logs_temp_dir = os.path.join(os.getcwd(), "logs", "temp")
            os.makedirs(logs_temp_dir, exist_ok=True)
            
            # Generate filename with timestamp
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{timestamp}_dashboards_table_export.yaml"
            file_path = os.path.join(logs_temp_dir, filename)
            
            # Save file
            with open(file_path, "wb") as f:
                f.write(file_content)
            
            logging.info(f"YAML file saved to: {file_path}")
            return file_path
            
        except Exception as e:
            logging.error(f"Error saving YAML file: {e}")
            raise
    
