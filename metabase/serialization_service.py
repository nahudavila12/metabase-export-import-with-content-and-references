"""
Metabase Serialization Service - Handles export/import using Metabase API serialization endpoints
"""

import logging
import os
import tarfile
import requests
import yaml

from typing import Dict, List


from api.app.schema.metabase_export_import_schema import CloudToCloudRequest
from api.app.utils.metabase.constants import MetabaseConstants
from api.app.utils.metabase.enums import MetabaseItemType, MetabaseResponseStatus
from api.app.utils.metabase_export_import_mappers import MetabaseExportImportMappers
from api.app.utils.settings import Settings

from .metabase_clean import MetabaseCleanService



class MetabaseSerializationService:
    """
    Metabase Serialization Service - Handles export/import using Metabase API serialization endpoints
    """
    
    def __init__(self):
        self.mappers = MetabaseExportImportMappers()
        self.clean_service = MetabaseCleanService()

    def _extract_filename_from_headers(self, headers: Dict) -> str: 
        """Extract filename from Content-Disposition header"""
        cd = headers.get("Content-Disposition", "")
        filename = None
        
        if "filename=" in cd:
            parts = cd.split("filename=")
            if len(parts) > 1:
                filename = parts[1].strip().strip('"').strip("'")
        
        if not filename.endswith(".tar.gz"):
            filename = f"{filename}.tar.gz"
        
        return filename
    
    def _extract_dashboard_info_from_archive(self, archive_path: str) -> Dict: 
        """
        Extract dashboard information from Metabase serialization archive using proper parsing
        
        Args:
            archive_path: Path to the .tar.gz archive
            
        Returns:
            Dict: Structure with dashboard items information
        """
        try:
            if os.path.exists(archive_path):
                logging.info(f"Archive size: {os.path.getsize(archive_path)} bytes")
            
            items = []
            parse_error_count = 0
            
            # Use tarfile to properly iterate through archive members
            with tarfile.open(archive_path, "r:gz") as tar:
                members = tar.getmembers()
                logging.info(f"Archive contains {len(members)} files/directories")
                
                # Log first few entries to understand structure (limited)
                limit = Settings.metabase_log_item_limit
                for i, member in enumerate(members[:limit]):
                    logging.info(f"Archive entry {i}: {member.name} ({'dir' if member.isdir() else 'file'})")
                
                # Process each file in the archive
                for member in members:
                    if not member.isfile() or not member.name.endswith(('.yaml', '.yml')):
                        continue
                    
                    try:
                        # Extract file content
                        file_obj = tar.extractfile(member)
                        if not file_obj:
                            continue
                            
                        content = file_obj.read().decode('utf-8')
                        file_data = yaml.safe_load(content)
                        
                        if not file_data or not isinstance(file_data, dict):
                            continue
                        
                        # Check if this is a Dashboard using serdes/meta information
                        serdes_meta = file_data.get('serdes/meta', [])
                        if not serdes_meta:
                            continue
                            
                        # Get the last serdes/meta entry (most specific)
                        last_meta = serdes_meta[-1] if isinstance(serdes_meta, list) else serdes_meta
                        entity_model = last_meta.get('model') if isinstance(last_meta, dict) else None
                        
                        if entity_model == 'Dashboard':
                            # Extract dashboard information
                            entity_id = last_meta.get('id') if isinstance(last_meta, dict) else None
                            
                            item = {
                                "type": MetabaseItemType.DASHBOARD.value,
                                "data": {
                                    "id": entity_id,
                                    "name": file_data.get("name"),
                                    "description": file_data.get("description", ""),
                                    "collection_id": file_data.get("collection_id"),
                                    "created_at": file_data.get("created_at"),
                                    "updated_at": file_data.get("updated_at"),
                                    "entity_id": entity_id,  # Add entity_id for reference
                                    "archived": file_data.get("archived", False)
                                }
                            }
                            items.append(item)
                            logging.info(f"Extracted dashboard: '{file_data.get('name')}' (Entity ID: {entity_id}) from {member.name}")
                    
                    except Exception as e:
                        limit = Settings.metabase_log_item_limit
                        if parse_error_count < limit:
                            logging.debug(f"Could not parse file {member.name}: {e}")
                            parse_error_count += 1
                        elif parse_error_count == limit:
                            logging.debug(f"... and more parse errors (limited to {limit} logs)")
                            parse_error_count += 1
                        continue

            result = {"items": items}
            logging.info(f"Returning result with {len(items)} dashboards")
            return result
                    
        except Exception as e:
            logging.error(f"EXCEPTION in _extract_dashboard_info_from_archive: {e}")
            logging.error(f"Exception type: {type(e)}")
            import traceback
            logging.error(f"Traceback: {traceback.format_exc()}")
            return {"items": []}
    

    def _extract_card_errors_from_text(self, response_text: str) -> List[str]: 
        """Extract card IDs that failed from response text """
        card_errors = []
        lines = response_text.split('\n')
        for line in lines:
            if "Failed to read file for Card" in line:
                # Extract card ID using string manipulation
                parts = line.split("Failed to read file for Card ")
                if len(parts) > 1:
                    card_part = parts[1].split()[0]
                    # Remove any trailing punctuation
                    card_id = card_part.rstrip('{},:;')
                    if card_id:
                        card_errors.append(card_id)
        return card_errors
    
    


    def _get_source_config(self, request: CloudToCloudRequest) -> Dict:
        """Get source Metabase configuration"""
       
        
        return {
            "site_url": request.source_metabase_url or Settings.metabase_prod_site_url,
            "api_key": request.source_metabase_api_key or Settings.metabase_prod_api_key
        }
    

    def _get_target_config(self, request: CloudToCloudRequest) -> Dict:
        """Get target Metabase configuration"""
        
        
        return {
            "site_url": request.target_metabase_url or Settings.metabase_site_url,
            "api_key": request.target_metabase_api_key or Settings.metabase_api_key
        }
    

    async def _call_metabase_export_api(
        self,
        metabase_url: str,
        api_key: str,
        export_params: Dict,
    ) -> Dict:
        """
        Export using the official serialization endpoint and save the .tar.gz
        in a persistent project path (logs/tmp/<uuid>.tar.gz).
        """
        try:
            headers = {"x-api-key": api_key}
            params = {
                # export only the indicated collection but include data model
                "all_collections": False,
                "settings": True,
                "data_model": True,
                "field_values": True,
                "database_secrets": False,
                "continue_on_error": True,
                "full_stacktrace": False,
            }
            if export_params.get("collection"):
                # The API accepts multiple "collection"; we send one
                params["collection"] = export_params["collection"]
            if export_params.get("dirname"):
                params["dirname"] = export_params["dirname"]

            url = f"{metabase_url}{MetabaseConstants.SERIALIZATION_EXPORT_ENDPOINT}"
            logging.info(f"Calling serialization export: {url} params={params}")

            resp = requests.post(
                url,
                headers=headers,
                params=params,
                timeout=MetabaseConstants.REQUEST_TIMEOUT,
                verify=False,
                stream=True,
            )
            
            if resp.status_code != MetabaseConstants.HTTP_OK:
                return {
                    "status": MetabaseResponseStatus.FAILED.value,
                    "error": f"Export failed: {resp.status_code} - {resp.text}",
                }

            base_dir = os.path.join(os.getcwd(), "logs", "tmp")
            os.makedirs(base_dir, exist_ok=True)
            filename = self._extract_filename_from_headers(resp.headers)
            archive_path = os.path.join(base_dir, filename)

            with open(archive_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            
            # Extract dashboard information from the serialization archive
            logging.info(f"CALLING _extract_dashboard_info_from_archive with path: {archive_path}")
            
            # DEBUG: Quick archive inspection
            try:
                with tarfile.open(archive_path, "r:gz") as tar:
                    members = tar.getmembers()
                    logging.info(f"QUICK INSPECTION: Archive has {len(members)} total members")
                    dashboard_like_files = [m.name for m in members if 'dashboard' in m.name.lower() or m.name.endswith('.yaml')]
                    logging.info(f"QUICK INSPECTION: Found {len(dashboard_like_files)} dashboard-like or YAML files (showing up to {Settings.metabase_log_item_limit}):")
                    for f in dashboard_like_files[:Settings.metabase_log_item_limit]:
                        logging.info(f"  - {f}")
            except Exception as e:
                logging.error(f"QUICK INSPECTION failed: {e}")
            
            try:
                exported_items = self._extract_dashboard_info_from_archive(archive_path)
                logging.info(f"RESULT from _extract_dashboard_info_from_archive: {exported_items}")
            except Exception as e:
                logging.error(f"ERROR in _extract_dashboard_info_from_archive: {e}")
                import traceback
                logging.error(f"Full traceback: {traceback.format_exc()}")
                exported_items = {"items": []}
            
            return {
                "status": MetabaseResponseStatus.SUCCESS.value,
                "data": {"archive_path": archive_path},
                "exported_count": len(exported_items.get("items", [])),
                "exported_items": exported_items,
            }
                
        except Exception as e:
            logging.error(f"Error calling Metabase export API: {e}")
            return {"status": MetabaseResponseStatus.FAILED.value, "error": str(e)}
    
    async def _call_metabase_import_api(
        self,
        metabase_url: str,
        api_key: str,
        export_data: Dict,
    ) -> Dict:
        """
        Import a serialization .tar.gz file using the official endpoint.
        Usa exclusivamente ruta en disco (archive_path) y luego elimina el archivo.
        """
        try:
            headers = {"x-api-key": api_key}
            params = {
                "continue_on_error": True,
                "full_stacktrace": False,
            }

            url = f"{metabase_url}{MetabaseConstants.SERIALIZATION_IMPORT_ENDPOINT}"
            archive_path = export_data.get("archive_path")
            if not archive_path or not os.path.exists(archive_path):
                return {
                    "status": MetabaseResponseStatus.FAILED.value,
                    "error": f"Archive file not found for import: {archive_path}",
                    "imported_count": 0,
                    "imported_items": {},
                }
            logging.info(f"Importing serialization file from: {archive_path}")
            fh = open(archive_path, "rb")
            files = {"file": (os.path.basename(archive_path), fh, "application/gzip")}
            logging.info(f"Calling serialization import: {url} params={params}")
            try:
                resp = requests.post(
                    url,
                    headers=headers,
                    params=params,
                    files=files,
                    timeout=MetabaseConstants.REQUEST_TIMEOUT,
                    verify=True,
                )
                logging.info(f"Serialization import response: {resp.status_code} - {resp.text}")
            except Exception as e:
                logging.error(f"Error during import request: {e}")
            finally:
                try:
                    fh.close()
                    #Note: for now we don't delete the file to facilitate diagnosis.
                    # We can clean it up after validating the entire flow.
                except Exception as e:
                    logging.warning(f"Could not close file handle for {archive_path}: {e}")

            if resp.status_code >= 200 and resp.status_code < 300:
                # Parse response to check for errors even in successful requests
                response_text = resp.text
                warnings = []
                errors = []
                
                # Look for specific error patterns in the response
                if "Failed to read file for Card" in response_text:
                    card_errors = self._extract_card_errors_from_text(response_text)
                    for card_id in card_errors:
                        errors.append(f"Missing card during import: {card_id}")
                
                if "Error during serialization" in response_text:
                    errors.append("Error in the serialization process")
                
                # Check for partial success
                success_status = MetabaseResponseStatus.SUCCESS.value
                if errors:
                    success_status = MetabaseResponseStatus.SUCCESS.value  # Still consider it success but with warnings
                    warnings.extend(errors)
                    logging.warning(f"Import completado con advertencias: {len(errors)} problemas encontrados")
                
                result = {
                    "status": success_status,
                    "imported_count": 1,
                    "imported_items": {},
                    "errors": errors,
                    "warnings": warnings,
                    "response_details": response_text[:1000] if len(response_text) > 1000 else response_text
                }
            else:
                # Parse error response for more details
                error_details = resp.text
                specific_error = "Import failed"
                
                if "Failed to read file for Card" in error_details:
                    specific_error = "Failed due to missing Cards in the serialization file"
                elif "serialization" in error_details.lower():
                    specific_error = "Error in the serialization process"
                elif resp.status_code == 500:
                    specific_error = "Server error during import"
                
                result = {
                    "status": MetabaseResponseStatus.FAILED.value,
                    "error": f"{specific_error}: {resp.status_code} - {error_details[:500]}",
                    "imported_count": 0,
                    "imported_items": {},
                    "response_details": error_details[:1000] if len(error_details) > 1000 else error_details
                }
            return result
                
        except Exception as e:
            logging.error(f"Error calling Metabase import API: {e}")
            return {"status": MetabaseResponseStatus.FAILED.value, "error": str(e), "imported_count": 0, "imported_items": {}}
    
    def _determine_export_target(self, request: CloudToCloudRequest) -> Dict: #listo
        """Determine what to export based on request parameters"""
        if request.collection_id or request.entity_id:
            return {
                "type": MetabaseItemType.COLLECTION.value,
                "identifier": request.collection_id or request.entity_id
            }
        elif request.dashboard_id or request.dashboard_name:
            return {
                "type": MetabaseItemType.DASHBOARD.value,
                "identifier": request.dashboard_id or request.dashboard_name
            }
        else:
            raise ValueError("Must specify collection_id, entity_id, collection_name, dashboard_id, or dashboard_name")
    