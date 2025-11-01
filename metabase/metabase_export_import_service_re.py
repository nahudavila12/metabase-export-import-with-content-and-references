"""
Main handler for Cloud to Cloud dashboard export/import operations
"""

import logging
import os
import tarfile
import tempfile
import traceback
import asyncio
import uuid
import pytz
import requests

from datetime import datetime
from typing import Dict


from api.app.schema.metabase_export_import_schema import CloudToCloudRequest, CloudToCloudResponse
from api.app.service import dashboard_service
from api.app.service.auth_service import get_user
from api.app.service.metabase.metabase_clean import MetabaseCleanService
from api.app.service.metabase.metabase_map import MetabaseMapService
from api.app.service.metabase.metabase_reference import MetabaseReferenceService
from api.app.service.metabase.serialization_service import MetabaseSerializationService
from api.app.utils.metabase.constants import  MetabaseConstants
from api.app.utils.metabase.enums import  MetabaseItemType, MetabaseResponseStatus
from api.app.utils.metabase.responses import ExportResponse, ImportResponse, MetabaseResponse
from api.app.utils.metabase_export_import_mappers import MetabaseExportImportMappers
from api.app.utils.settings import Settings




class MetabaseExportImportService:
    """
    Main handler for Cloud to Cloud dashboard export/import operations
    """
    
    def __init__(self):
        self.mappers = MetabaseExportImportMappers()        
        self.reference_service = MetabaseReferenceService()
        self.map_service = MetabaseMapService()
        self.clean_service = MetabaseCleanService()
        self.serialization_service = MetabaseSerializationService()
        # Remove per-step export jobs; we keep only full-flow jobs
        # In-memory job store for full cloud-to-cloud flow
        if not hasattr(self.__class__, "_full_flow_jobs"):
            self.__class__._full_flow_jobs = {}
        # In-memory job store for reference-only (steps 2 & 4) flow
        if not hasattr(self.__class__, "_reference_flow_jobs"):
            self.__class__._reference_flow_jobs = {}

    # Removed: per-step export job helpers

    # --------------------
    # Full Cloud-to-Cloud Flow Job helpers
    # --------------------
    async def start_full_flow_job(self, request: CloudToCloudRequest) -> Dict:
        """
        Start the entire export->reference export->import->reference import flow in background.
        Returns a job_id to poll status.
        """
        job_id = str(uuid.uuid4())
        self.__class__._full_flow_jobs[job_id] = {
            "status": "running",
            "created_at": datetime.now(pytz.utc).isoformat(),
            "updated_at": datetime.now(pytz.utc).isoformat(),
            "result": None,
            "error": None,
        }

        async def _runner():
            try:
                # Offload the async flow to a dedicated thread to avoid blocking the main event loop
                async def _run_full_flow_async():
                    return await self.export_import_dashboards_cloud_to_cloud(request)
                result = await asyncio.to_thread(lambda: asyncio.run(_run_full_flow_async()))
                self.__class__._full_flow_jobs[job_id]["result"] = result
                self.__class__._full_flow_jobs[job_id]["status"] = "completed"
            except Exception as exc:
                self.__class__._full_flow_jobs[job_id]["error"] = str(exc)
                self.__class__._full_flow_jobs[job_id]["status"] = "failed"
            finally:
                self.__class__._full_flow_jobs[job_id]["updated_at"] = datetime.now(pytz.utc).isoformat()

        asyncio.create_task(_runner())
        return {"job_id": job_id, "status": "running"}

    def get_full_flow_job_status(self, job_id: str) -> Dict | None:
        """
        Get current full flow job status/result.
        """
        return self.__class__._full_flow_jobs.get(job_id)

    # --------------------
    # Reference-only (Steps 2 & 4) async flow helpers
    # --------------------
    async def start_reference_flow_job(self) -> Dict:
        """
        Start the reference-only flow (Step 2: export reference, Step 4: import reference) in background.
        Returns a job_id to poll status.
        """
        job_id = str(uuid.uuid4())
        self.__class__._reference_flow_jobs[job_id] = {
            "status": "running",
            "created_at": datetime.now(pytz.utc).isoformat(),
            "updated_at": datetime.now(pytz.utc).isoformat(),
            "result": None,
            "error": None,
        }

        async def _runner():
            try:
                async def _run_reference_flow_async():
                    # Step 2
                    ref_export = await self.export_reference()
                    # Step 4
                    ref_import = await self.import_reference(ref_export.data if hasattr(ref_export, "data") else None)
                    return {
                        "reference_export_details": getattr(ref_export, "data", {}),
                        "reference_import_details": getattr(ref_import, "data", {}),
                        "status": MetabaseResponseStatus.SUCCESS.value
                    }
                result = await asyncio.to_thread(lambda: asyncio.run(_run_reference_flow_async()))
                self.__class__._reference_flow_jobs[job_id]["result"] = result
                self.__class__._reference_flow_jobs[job_id]["status"] = "completed"
            except Exception as exc:
                self.__class__._reference_flow_jobs[job_id]["error"] = str(exc)
                self.__class__._reference_flow_jobs[job_id]["status"] = "failed"
            finally:
                self.__class__._reference_flow_jobs[job_id]["updated_at"] = datetime.now(pytz.utc).isoformat()

        asyncio.create_task(_runner())
        return {"job_id": job_id, "status": "running"}

    def get_reference_flow_job_status(self, job_id: str) -> Dict | None:
        """Get current reference-only flow job status/result."""
        return self.__class__._reference_flow_jobs.get(job_id)

    # Public thin wrappers to execute each step independently (for timeout-safe endpoints)
    async def export_content(self, request: CloudToCloudRequest) -> MetabaseResponse:
        """
        Public wrapper for Step 1: Export content from source Metabase Cloud.
        Minimal logic: derive source config and delegate to internal method.
        """
        source_config = self._get_source_config(request)
        return await self._export_content_from_metabase_cloud(request=request, source_config=source_config)

    async def export_reference(self, export_result: dict | None = None) -> MetabaseResponse:
        """
        Public wrapper for Step 2: Export dashboard references from MySQL (DEV API).
        Does not require the export_result for current implementation, kept for future compatibility.
        """
        return await self._export_reference_from_mysql(export_result or {})

    async def import_content(self, request: CloudToCloudRequest, export_result: dict | None = None) -> MetabaseResponse:
        """
        Public wrapper for Step 3: Import content to target Metabase Cloud.
        If export_result is not provided, the internal logic already falls back to the latest archive.
        """
        target_config = self._get_target_config(request)
        return await self._import_content_to_metabase_cloud(
            export_result=export_result or {},
            target_config=target_config,
            request=request
        )

    async def import_reference(self, reference_export_result: dict | None = None) -> MetabaseResponse:
        """
        Public wrapper for Step 4: Import dashboard references to MySQL.
        If reference_export_result is not provided, internal logic finds the latest YAML in logs/temp.
        """
        return await self._import_reference_to_mysql(reference_export_result or {})
    
    async def export_import_dashboards_cloud_to_cloud(
        self,
        request: CloudToCloudRequest,
        **_: dict,
    ) -> CloudToCloudResponse:
        """
        Main handler for Cloud to Cloud export/import using Metabase serialization
        
        Performs 4 steps:
        1. Export content from source Metabase Cloud (using serialization)
        2. Export reference from MySQL database
        3. Import content to target Metabase Cloud (using serialization)
        4. Import reference to MySQL database
        
        Args:
            request: Cloud to Cloud request parameters
            
        Returns:
            CloudToCloudResponse: Results of the export/import operation
        """
        try:
            logging.info(MetabaseConstants.LOG_STARTING_EXPORT)
            
            # Validate environment variables are configured
            if not self.mappers.validate_environment_config():
                return self._create_error_response(MetabaseConstants.ERROR_MISSING_CONFIG)
            
            # Get source and target configuration
            
            source_config = self._get_source_config(request)
            target_config = self._get_target_config(request)
            
            # Step 1: Export content from source Metabase Cloud using serialization
            logging.info(MetabaseConstants.LOG_EXPORT_CONTENT)
            export_result = await self._export_content_from_metabase_cloud(
                request=request,
                source_config=source_config
            )
            
            if export_result.status != MetabaseResponseStatus.SUCCESS.value:
                return self._create_error_response(f"Export failed: {export_result.error}")
            
            # Step 2: Export reference from MySQL database
            logging.info(MetabaseConstants.LOG_EXPORT_REFERENCE)
            reference_export_result = await self._export_reference_from_mysql(export_result.data)
            
            # Step 3: Import content to target Metabase Cloud using serialization
            logging.info(MetabaseConstants.LOG_IMPORT_CONTENT)
            import_result = await self._import_content_to_metabase_cloud(
                export_result=export_result.data,
                target_config=target_config,
                request=request
            )
            
            # Step 4: Import reference to MySQL database
            logging.info(MetabaseConstants.LOG_IMPORT_REFERENCE)
            reference_import_result = await self._import_reference_to_mysql(reference_export_result.data)
            
            # Create entity ID mapping
            entity_id_mapping = self.mappers.create_entity_id_mapping(export_result.data, import_result.data)
            
            # Cleanup temporary files
            await self.clean_service._cleanup_temp_files(export_result.data.get("temp_dir"))
            
            return CloudToCloudResponse(
                status=MetabaseResponseStatus.SUCCESS.value,
                exported_count=export_result.data.get("exported_count", 0),
                imported_count=import_result.data.get("imported_count", 0),
                entity_id_mapping=entity_id_mapping,
                errors=import_result.data.get("errors", []) + reference_import_result.data.get("errors", []),
                export_details=export_result.data,
                import_details=import_result.data,
                reference_export_details=reference_export_result.data,
                reference_import_details=reference_import_result.data
            )
            
        except Exception as e:
            logging.error(f"Error in Cloud to Cloud export/import: {e}")
            return self._create_error_response(f"Failed to perform Cloud to Cloud export/import: {str(e)}")
    
    def _get_source_config(self, request: CloudToCloudRequest) -> Dict:
        """Get source Metabase configuration"""
        
        source_config = {
            "site_url": request.source_metabase_url or Settings.metabase_prod_site_url,
            "api_key": request.source_metabase_api_key or Settings.metabase_prod_api_key
        }
        
        return source_config
    
    def _get_target_config(self, request: CloudToCloudRequest) -> Dict:
        """Get target Metabase configuration"""
        
        target_config = {
            "site_url": request.target_metabase_url or Settings.metabase_site_url,
            "api_key": request.target_metabase_api_key or Settings.metabase_api_key
        }
        
        return target_config
    
    async def _export_content_from_metabase_cloud(
        self, 
        request: CloudToCloudRequest,
        source_config: Dict
    ) -> MetabaseResponse:
        """
        Step 1: Export content from source Metabase Cloud using API serialization
        
        Args:
            request: Cloud to Cloud request parameters
            source_config: Source Metabase configuration
            
        Returns:
            MetabaseResponse: Export result with content and metadata
        """
        try:
            logging.info(f"Exporting content from source Metabase: {source_config['site_url']}")
            
            # Determine what to export
            export_target = self.serialization_service._determine_export_target(request)

            # Create temporary directory for export
            temp_dir = tempfile.mkdtemp()
            
            # Prepare export parameters
            export_params = {}
            
            if export_target['type'] == MetabaseItemType.COLLECTION.value:
                if request.collection_id:
                    export_params['collection'] = request.collection_id
                elif request.entity_id:
                    export_params['collection'] = request.entity_id
            
            # Call Metabase export API
            export_result = await self._call_metabase_export_api(
                source_config['site_url'],
                source_config['api_key'],
                export_params,
                temp_dir
            )
            
            if export_result['status'] == MetabaseResponseStatus.SUCCESS.value:
                logging.info("Export completed successfully")
                
                return ExportResponse.success(
                    data={
                        "export_data": export_result['data'],
                        "export_target": export_target,
                        "exported_count": export_result.get("exported_count", 0),
                        "exported_items": export_result.get("exported_items", {}),
                        "export_timestamp": datetime.now(pytz.utc).isoformat(),
                        "temp_dir": temp_dir
                    }
                )
            else:
                error_msg = f"Export failed: {export_result.get('error', 'Unknown error')}"
                logging.error(error_msg)
                return MetabaseResponse.error(error_msg)
                
        except Exception as e:
            logging.error(f"Error exporting content from Metabase Cloud: {e}")
            return MetabaseResponse.error(str(e))
    
    async def _import_content_to_metabase_cloud(
        self,
        export_result: Dict,
        target_config: Dict,
        request: CloudToCloudRequest
    ) -> MetabaseResponse:
        """
        Step 3: Import content to target Metabase Cloud using API serialization
        
        Args:
            export_result: Result from export operation
            target_config: Target Metabase configuration
            request: Cloud to Cloud request parameters
            
        Returns:
            MetabaseResponse: Import result with counts and errors
        """
        try:
            
            export_data = export_result.get("export_data") if isinstance(export_result, dict) else None
            if not export_data:
                logging.error("Missing 'export_data' from export_result. Falling back to latest archive in logs/tmp")
                fallback_path = self.clean_service._find_latest_archive_path()
                if not fallback_path:
                    return ImportResponse.failed(
                        "Missing export_data and no archive found in logs/tmp",
                        data={
                            "imported_count": 0,
                            "imported_items": {},
                            "import_timestamp": datetime.now(pytz.utc).isoformat(),
                            "errors": ["Missing export_data and no archive found in logs/tmp"]
                        }
                    )
                export_data = {"archive_path": fallback_path}
            
            try:
                archive_path = export_data.get("archive_path")
                if archive_path and os.path.exists(archive_path):
                    # Validate and possibly fix the serialization archive
                    logging.info("Validating serialization archive integrity...")
                    validation_result = self.clean_service._validate_serialization_integrity(archive_path)
                    
                    if validation_result["missing_dependencies"]:
                        logging.warning(f"Found {len(validation_result['missing_dependencies'])} missing dependencies")
                        for dep in validation_result["missing_dependencies"]:
                            logging.warning(f"  - {dep['type']} {dep['file']}: Missing card {dep['missing_card']}")
                    
                    # Process file (replacements and dependency fixing)
                    self.clean_service._rewrite_serialization_archive(archive_path)
                    logging.info("Serialization archive processed and fixed")
            except Exception as e:
                logging.warning(f"Could not process serialization archive: {e}")

            # Prepare import parameters
            import_params = {
                "overwrite": request.overwrite_existing
            }
            
            # Call Metabase import API with enhanced error handling
            import_result = await self._call_metabase_import_api(
                target_config['site_url'],
                target_config['api_key'],
                export_data,
                import_params
            )
            
            if import_result['status'] == MetabaseResponseStatus.SUCCESS.value:
                warnings = import_result.get("warnings", [])
                errors = import_result.get("errors", [])
                
                if warnings or errors:
                    logging.warning(f"Import completed with warnings: {len(warnings)} warnings, {len(errors)} errors")
                    for warning in warnings:
                        logging.warning(f"  - {warning}")
                else:
                    logging.info("Import completed successfully")
                
                return ImportResponse.success(
                    data={
                        "imported_count": import_result.get("imported_count", 0),
                        "imported_items": import_result.get("imported_items", {}),
                        "import_timestamp": datetime.now(pytz.utc).isoformat(),
                        "errors": errors,
                        "warnings": warnings,
                        "response_details": import_result.get("response_details", "")
                    }
                )
            else:
                error_msg = f"Import failed: {import_result.get('error', 'Unknown error')}"
                logging.error(error_msg)
                return ImportResponse.failed(
                    error_msg,
                    data={
                        "imported_count": 0,
                        "imported_items": {},
                        "import_timestamp": datetime.now(pytz.utc).isoformat(),
                        "errors": [error_msg],
                        "response_details": import_result.get("response_details", "")
                    }
                )
                
        except Exception as e:
            logging.error(f"Error importing content to Metabase Cloud: {e}")
            return ImportResponse.failed(
                str(e),
                data={
                    "imported_count": 0,
                    "imported_items": {},
                    "import_timestamp": datetime.now(pytz.utc).isoformat(),
                    "errors": [str(e)]
                }
            )
    
    async def _call_metabase_export_api(
        self,
        metabase_url: str,
        api_key: str,
        export_params: Dict,
        temp_dir: str,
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
                "full_stacktrace": True,
            }
            if export_params.get("collection"):
                # The API accepts multiple "collection"; we send one
                params["collection"] = export_params["collection"]
            if export_params.get("dirname"):
                params["dirname"] = export_params["dirname"]

            url = f"{metabase_url}{MetabaseConstants.SERIALIZATION_EXPORT_ENDPOINT}"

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
            filename = self.serialization_service._extract_filename_from_headers(resp.headers)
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
                    logging.info(f"QUICK INSPECTION: Found {len(dashboard_like_files)} dashboard-like or YAML files:")
                    for f in dashboard_like_files[:10]:  # Show first 10
                        logging.info(f"  - {f}")
            except Exception as e:
                logging.error(f"QUICK INSPECTION failed: {e}")
            
            try:
                exported_items = self.serialization_service._extract_dashboard_info_from_archive(archive_path)
                logging.info(f"RESULT from _extract_dashboard_info_from_archive: {exported_items}")
            except Exception as e:
                logging.error(f"ERROR in _extract_dashboard_info_from_archive: {e}")
                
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
        import_params: Dict
    ) -> Dict:
        """
        Import a serialization .tar.gz file using the official endpoint.
        Usa exclusivamente ruta en disco (archive_path) y luego elimina el archivo.
        """
        try:
            headers = {"x-api-key": api_key}
            params = {
                "continue_on_error": True,  # required by the user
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
            try:
                resp = requests.post(
                    url,
                    headers=headers,
                    params=params,
                    files=files,
                    timeout=MetabaseConstants.REQUEST_TIMEOUT,
                    verify=False,
                )
            finally:
                try:
                    fh.close()
                except Exception as e:
                    logging.warning(f"Could not close file handle for {archive_path}: {e}")

            if resp.status_code >= 200 and resp.status_code < 300:
                # Parse response to check for errors even in successful requests
                response_text = resp.text
                warnings = []
                errors = []
                
                # Look for specific error patterns in the response
                if "Failed to read file for Card" in response_text:
                    card_errors = self.serialization_service._extract_card_errors_from_text(response_text)
                    for card_id in card_errors:
                        errors.append(f"Missing card during import: {card_id}")
                
                if "Error during serialization" in response_text:
                    errors.append("Error in the serialization process")
                
                # Check for partial success
                success_status = MetabaseResponseStatus.SUCCESS.value
                if errors:
                    success_status = MetabaseResponseStatus.SUCCESS.value  # Still consider it success but with warnings
                    warnings.extend(errors)
                    logging.warning(f"Import completed with warnings: {len(errors)} problems found")
                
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
                    specific_error = "Error internal server Metabase"
                
                result = {
                    "status": MetabaseResponseStatus.FAILED.value,
                    "error": f"{specific_error}: {resp.status_code} - {error_details[:500]}",
                    "imported_count": 0,
                    "imported_items": {},
                    "response_details": error_details[:1000] if len(error_details) > 1000 else error_details
                }
            # Note: for now we do not delete the file to facilitate diagnosis.
            # We can clean it later after validating the entire flow.
            return result
                
        except Exception as e:
            logging.error(f"Error calling Metabase import API: {e}")
            return {"status": MetabaseResponseStatus.FAILED.value, "error": str(e), "imported_count": 0, "imported_items": {}}
    
    
    async def _export_reference_from_mysql(self, export_result: Dict) -> MetabaseResponse:
        """
        Step 2: Export dashboard references from MySQL database using optimized API call
        
        Args:
            export_result: Result from export operation containing collection info
            
        Returns:
            MetabaseResponse: Export result with dashboard references
        """
        try:
            logging.info(" Using optimized API call to export dashboard references from DEV MySQL database")
            
            # Authenticate with DEV API using environment variables
            dev_api_url = Settings.dev_api_url
            dev_username = Settings.dev_api_username
            dev_password = Settings.dev_api_password
            
            # Validate configuration
            if not dev_api_url or not dev_username or not dev_password:
                missing_vars = []
                if not dev_api_url:
                    missing_vars.append("DEV_API_URL")
                if not dev_username:
                    missing_vars.append("DEV_API_USERNAME")
                if not dev_password:
                    missing_vars.append("DEV_API_PASSWORD")
                return MetabaseResponse.error(f"Missing environment variables: {', '.join(missing_vars)}")
            
            # Step 1: Authenticate
            auth_result = await self.reference_service._authenticate_api(dev_api_url, dev_username, dev_password)
            if not auth_result["success"]:
                return MetabaseResponse.error(f"DEV API authentication failed: {auth_result['error']}")
            
            # Step 2: Call export endpoint
            export_result = await self.reference_service._call_dev_api_export(dev_api_url, auth_result["token"])
            if not export_result["success"]:
                return MetabaseResponse.error(f"DEV MySQL export failed: {export_result['error']}")
            
            # Step 3: Save YAML file to logs/temp
            yaml_file_path = self.map_service._save_yaml_to_logs_temp(export_result["file_content"])
            
            result = {
                "export_timestamp": datetime.now(pytz.utc).isoformat(),
                "yaml_file_path": yaml_file_path,
                "file_content": export_result["file_content"],
                "status": MetabaseResponseStatus.SUCCESS.value
            }
            
            return MetabaseResponse.success(data=result)
            
        except Exception as e:
            logging.error(f"Error exporting dashboard references from MySQL: {e}")
            return MetabaseResponse.error(str(e))
        

    async def _import_reference_to_mysql(self, reference_export_result: Dict) -> MetabaseResponse:
        """
        Step 4: Import dashboard references to MySQL database using optimized dashboard_service
        
        Args:
            reference_export_result: Result from export reference operation
            
        Returns:
            MetabaseResponse: Import result
        """
        try:
            
            # Step 1: Find the latest YAML file in logs/temp
            latest_yaml_path = self.reference_service._find_latest_yaml_file_in_logs_temp()
            if not latest_yaml_path:
                return MetabaseResponse.error("No YAML files found in logs/temp directory")

            # Step 2: Create UploadFile object from the file
            upload_file = self.reference_service._create_upload_file_from_path(latest_yaml_path)
            if not upload_file:
                return MetabaseResponse.error(f"Could not read YAML file: {latest_yaml_path}")

            # Step 3: Get user for import using environment variable
            local_username = Settings.local_api_username
            if not local_username:
                return MetabaseResponse.error("Missing environment variable: LOCAL_API_USERNAME")
            
            current_user = get_user(local_username)  # Username instead of ID
            if not current_user:
                return MetabaseResponse.error(f"User {local_username} not found")

            # Step 4: Call dashboard_service.dashboards_import directly
            
            result = await dashboard_service.dashboards_import(upload_file, current_user)
                        
            response_data = {
                "status": MetabaseResponseStatus.SUCCESS.value,
                "import_timestamp": datetime.now(pytz.utc).isoformat(),
                "imported_count": result.dashboards_created,
                "updated_count": result.dashboards_updated,
                "total_processed": result.dashboards_created + result.dashboards_updated,
                "yaml_file_used": latest_yaml_path,
                "service_status": result.status,
                "service_message": result.message,
                "errors": []
            }
            
            return MetabaseResponse.success(data=response_data)
                
        except Exception as e:
            error_msg = f"Error in optimized dashboard import: {e}"
            logging.error(error_msg)
            return MetabaseResponse.error(error_msg)
        
        
    def _create_error_response(self, error_message: str) -> CloudToCloudResponse:
        """Create error response for Cloud to Cloud operations"""
        return CloudToCloudResponse(
            status=MetabaseResponseStatus.FAILED.value,
            exported_count=0,
            imported_count=0,
            entity_id_mapping={},
            errors=[error_message],
            export_details={},
            import_details={},
            reference_export_details={},
            reference_import_details={}
        )