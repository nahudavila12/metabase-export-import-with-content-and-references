"""
Main handler for Cloud to Cloud dashboard export/import operations
"""

import glob
import logging
import os
import requests
import yaml


from datetime import datetime
from io import BytesIO
from typing import Dict, Optional


from fastapi import UploadFile

from api.app.service import dashboard_service
from api.app.utils.metabase.responses import MetabaseResponse
from api.app.utils.metabase_export_import_mappers import MetabaseExportImportMappers
from api.app.utils.settings import Settings


class MetabaseReferenceService:
    """
    Main handler for Cloud to Cloud dashboard export/import operations
    """
    
    def __init__(self):
        self.mappers = MetabaseExportImportMappers()
    
    async def import_latest_yaml_file(self) -> MetabaseResponse:
        """
        Import dashboards using the latest YAML file from logs/temp directory
        This method replicates the successful curl behavior without API-to-API calls
        """
        try:            
            # Step 1: Find the latest YAML file in logs/temp
            latest_yaml_path = self._find_latest_yaml_file()
            if not latest_yaml_path:
                return MetabaseResponse.error("No YAML files found in logs/temp directory")

            # Step 2: Read the YAML file content
            yaml_content = self._read_yaml_file(latest_yaml_path)
            if not yaml_content:
                return MetabaseResponse.error(f"Could not read YAML file: {latest_yaml_path}")

            # Step 3: Call dashboard_service.dashboards_import directly (like your successful curl)
            import_result = await self._import_yaml_directly(yaml_content)
            if not import_result["success"]:
                return MetabaseResponse.error(f"Direct YAML import failed: {import_result['error']}")
            
            return MetabaseResponse.success(
                message="YAML import completed using latest file",
                data={
                    "yaml_file_used": latest_yaml_path,
                    "total_dashboards": import_result.get("total_dashboards", 0),
                    "created_dashboards": import_result.get("created_dashboards", 0),
                    "updated_dashboards": import_result.get("updated_dashboards", 0),
                    "import_details": import_result
                }
            )
            
        except Exception as e:
            error_msg = f"Error in optimized YAML import: {e}"
            logging.error(error_msg)
            return MetabaseResponse.error(error_msg)




    async def _authenticate_api(self, api_url: str, username: str, password: str) -> Dict:
        """Authenticate with API using form data"""
        try:
            
            auth_data = {"username": username, "password": password}
            
            response = requests.post(
                f"{api_url}/login",
                data=auth_data,
                timeout=30,
                verify=True
            )
            
            if response.status_code == 200:
                response_json = response.json()
                token = response_json.get("access_token")
                if token:
                    logging.info(f"Successfully authenticated with {api_url}")
                    return {"success": True, "token": token}
                else:
                    return {"success": False, "error": "No access token in response"}
            else:
                return {"success": False, "error": f"Authentication failed: {response.status_code} - {response.text}"}
                
        except Exception as e:
            return {"success": False, "error": f"Authentication error: {e}"}




    async def _call_dev_api_export(self, dev_api_url: str, token: str) -> Dict:
        """Call DEV API export endpoint"""
        try:
            logging.info("Calling DEV API export (MySQL-based)")
            
            headers = {
                "Authorization": f"Bearer {token}",
                "accept": "text/yaml"
            }
            
            response = requests.get(
                f"{dev_api_url}/export-dashboards/?email_validation_required=true",
                headers=headers,
                timeout=60,
                verify=True
            )
            
            if response.status_code == 200:
                logging.info("Successfully exported dashboards from DEV MySQL database")
                return {
                    "success": True,
                    "file_content": response.content,
                    "filename": response.headers.get('content-disposition', 'dashboards_table_export.yaml')
                }
            else:
                return {"success": False, "error": f"Export failed: {response.status_code} - {response.text}"}
                
        except Exception as e:
            return {"success": False, "error": f"Export error: {e}"}





    
    def _find_latest_yaml_file_in_logs_temp(self) -> str:
        """Find the most recent YAML file in logs/temp"""
        try:
            logs_temp_dir = os.path.join(os.getcwd(), "logs", "temp")
            if not os.path.exists(logs_temp_dir):
                return None
            
            yaml_files = []
            for filename in os.listdir(logs_temp_dir):
                if filename.endswith('.yaml') and 'dashboards_table_export' in filename:
                    file_path = os.path.join(logs_temp_dir, filename)
                    mtime = os.path.getmtime(file_path)
                    yaml_files.append((mtime, file_path))
            
            if not yaml_files:
                return None
            
            # Sort by modification time, most recent first
            yaml_files.sort(reverse=True)
            latest_file = yaml_files[0][1]
            
            logging.info(f"Found latest YAML file: {latest_file}")
            return latest_file
            
        except Exception as e:
            logging.error(f"Error finding latest YAML file: {e}")
            return None




    def _create_upload_file_from_path(self, file_path: str):
        """Create a FastAPI UploadFile object from file path"""
        try:            
            with open(file_path, 'rb') as f:
                file_content = f.read()
            
            filename = os.path.basename(file_path)
            file_obj = BytesIO(file_content)
            
            # Create UploadFile-like object
            upload_file = UploadFile(
                filename=filename,
                file=file_obj,
                headers={"content-type": "application/x-yaml"}
            )
            
            logging.info(f"Created UploadFile object for: {filename}")
            return upload_file
            
        except Exception as e:
            logging.error(f"Error creating UploadFile: {e}")
            return None
    


    def _save_yaml_to_temp(self, yaml_content: bytes, filename: str) -> Optional[str]:
        """
        Save YAML content to logs/temp directory in the repository for debugging and import
        
        Args:
            yaml_content: YAML content as bytes
            filename: Original filename from Content-Disposition header
            
        Returns:
            Optional[str]: Path to saved file or None if failed
        """
        try:
            
            # Create timestamp for unique filename
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            
            # Ensure filename has .yaml extension
            if not filename.endswith('.yaml') and not filename.endswith('.yml'):
                filename = f"{filename}.yaml"
            
            # Create filename with timestamp
            temp_filename = f"{timestamp}_{filename}"
            
            # Create logs/temp directory in the repository root
            repo_root = os.getcwd()  # Assuming we're running from the repo root
            logs_temp_dir = os.path.join(repo_root, "logs", "temp")
            
            # Create directory if it doesn't exist
            os.makedirs(logs_temp_dir, exist_ok=True)
            
            # Full path to the file
            temp_file_path = os.path.join(logs_temp_dir, temp_filename)
            
            # Write YAML content to file
            with open(temp_file_path, 'wb') as f:
                f.write(yaml_content)
            
            
            return temp_file_path
            
        except Exception as e:
            logging.error(f"Error saving YAML to logs/temp directory: {e}")
            return None

    def _count_dashboards_in_yaml(self, yaml_content: bytes) -> int:
        """Count number of dashboards in YAML content for logging"""
        try:
            yaml_text = yaml_content.decode('utf-8')
            data = yaml.safe_load(yaml_text)
            
            if isinstance(data, dict) and 'dashboards' in data:
                return len(data.get('dashboards', []))
            elif isinstance(data, list):
                return len(data)
            else:
                return 0
        except Exception:
            return 0

    def _find_latest_yaml_file(self) -> Optional[str]:
        """
        Find the latest YAML file in logs/temp directory
        Returns the full path to the latest file or None if not found
        """
        try:
            
            logs_temp_dir = os.path.join(os.getcwd(), "logs", "temp")
            if not os.path.exists(logs_temp_dir):
                logging.warning(f"logs/temp directory not found: {logs_temp_dir}")
                return None
            
            yaml_files = []
            for filename in os.listdir(logs_temp_dir):
                if filename.endswith("_dashboards_table_export.yaml"):
                    file_path = os.path.join(logs_temp_dir, filename)
                    try:
                        mtime = os.path.getmtime(file_path)
                        yaml_files.append((mtime, file_path, filename))
                    except Exception as e:
                        logging.warning(f"Could not get mtime for {filename}: {e}")
                        continue
            
            if not yaml_files:
                logging.warning("No YAML files found in logs/temp directory")
                return None
            
            # Sort by modification time (newest first)
            yaml_files.sort(reverse=True, key=lambda x: x[0])
            latest_file = yaml_files[0]
            
            limit = Settings.metabase_log_item_limit
            logging.info(f"Found {len(yaml_files)} YAML files in logs/temp (showing up to {limit})")
            for mtime, path, name in yaml_files[:limit]:
                logging.debug(f"  - {name} (modified: {datetime.fromtimestamp(mtime)})")
            logging.info(f"Latest file: {latest_file[2]} (modified: {datetime.fromtimestamp(latest_file[0])})")
            
            return latest_file[1]  # Return full path
            
        except Exception as e:
            logging.error(f"Error finding latest YAML file: {e}")
            return None
    
    def _read_yaml_file(self, file_path: str) -> Optional[bytes]:
        """
        Read YAML file content as bytes
        """
        try:
            with open(file_path, 'rb') as f:
                content = f.read()
            
            logging.info(f"Successfully read YAML file: {file_path}")
            logging.info(f"File size: {len(content)} bytes")
            return content
            
        except Exception as e:
            logging.error(f"Error reading YAML file {file_path}: {e}")
            return None
    
    async def _import_yaml_directly(self, yaml_content: bytes) -> Dict:
        """
        Import YAML content directly using dashboard_service.dashboards_import
        This replicates the successful curl behavior
        """
        try:
                        
            yaml_io = BytesIO(yaml_content)
            upload_file = UploadFile(
                file=yaml_io,
                filename="dashboards_table_export.yaml",
                headers={"content-type": "text/yaml"}
            )
            
            # Get the user (same user as in your successful curl)
            # Use environment variable
            username = Settings.local_api_username
            if not username:
                return {"success": False, "error": "Missing environment variable: LOCAL_API_USERNAME"}

            logging.info(f"Using user: {username}")

            # Call dashboard_service.dashboards_import directly (same as your curl endpoint)
            result = await dashboard_service.dashboards_import(upload_file, username)

            logging.info(f"Direct import completed successfully")
            logging.info(f"Created: {result.dashboards_created}, Updated: {result.dashboards_updated}")
            
            return {
                "success": True,
                "created_dashboards": result.dashboards_created,
                "updated_dashboards": result.dashboards_updated,
                "total_dashboards": result.dashboards_created + result.dashboards_updated,
                "status": result.status,
                "message": result.message
            }
            
        except Exception as e:
            error_msg = f"Error in direct YAML import: {e}"
            logging.error(error_msg)
            return {"success": False, "error": error_msg}

    def _load_yaml_from_logs_temp(self, filename_pattern: str = None) -> Optional[bytes]:
        """
        Load YAML file from logs/temp directory for import operations
        
        Args:
            filename_pattern: Pattern to match filename (e.g., "dashboards_table_export")
            
        Returns:
            Optional[bytes]: YAML content as bytes or None if not found
        """
        try:           
            
            # Get logs/temp directory
            repo_root = os.getcwd()
            logs_temp_dir = os.path.join(repo_root, "logs", "temp")
            
            if not os.path.exists(logs_temp_dir):
                logging.warning(f"logs/temp directory not found: {logs_temp_dir}")
                return None
            
            # Find matching files
            if filename_pattern:
                pattern = os.path.join(logs_temp_dir, f"*{filename_pattern}*.yaml")
            else:
                pattern = os.path.join(logs_temp_dir, "*.yaml")
            
            matching_files = glob.glob(pattern)
            
            if not matching_files:
                logging.warning(f"No YAML files found matching pattern: {pattern}")
                return None
            
            # Get the most recent file
            latest_file = max(matching_files, key=os.path.getmtime)
            
            # Read file content
            with open(latest_file, 'rb') as f:
                yaml_content = f.read()
            

            return yaml_content
            
        except Exception as e:
            logging.error(f"Error loading YAML from logs/temp: {e}")
            return None