"""
metabase_export_import_schema.py
"""
import pytz
from pydantic import BaseModel, Field, HttpUrl
from typing import Dict, List, Optional
from datetime import datetime



class CloudToCloudRequest(BaseModel):
    """Request for Cloud to Cloud dashboard export/import with environment separation"""
    collection_id: str = Field(..., description="Collection ID to export/import (e.g., '30')", example="30")
    collection_name: Optional[str] = Field(None, description="Specific collection to export/import")
    entity_id: Optional[str] = Field(None, description="Entity ID for collection export/import")
    dashboard_name: Optional[str] = Field(None, description="Specific dashboard name to export/import")
    dashboard_id: Optional[int] = Field(None, description="Specific dashboard ID to export/import")
    operation_type: str = Field(default="export_import", description="Type of operation to perform")
    source_metabase_url: Optional[str] = Field(None, description="Source Metabase URL (uses environment variable if not provided)")
    source_metabase_api_key: Optional[str] = Field(None, description="Source Metabase API key (uses environment variable if not provided)")
    target_metabase_url: Optional[str] = Field(None, description="Target Metabase URL (uses environment variable if not provided)")
    target_metabase_api_key: Optional[str] = Field(None, description="Target Metabase API key (uses environment variable if not provided)")
    overwrite_existing: bool = Field(default=True, description="Whether to overwrite existing collection/dashboard")
    include_database_connection: bool = Field(default=False, description="Include database connection details in export")


class CloudToCloudResponse(BaseModel):
    """Response for Cloud to Cloud operation"""
    status: str = Field(..., description="Operation status (success/failure)")
    exported_count: int = Field(..., ge=0, description="Number of items exported")
    imported_count: int = Field(..., ge=0, description="Number of items imported")
    entity_id_mapping: Dict[str, Dict] = Field(
        default_factory=dict, 
        description="Mapping of entity IDs with import status and metadata"
    )
    errors: List[str] = Field(
        default_factory=list, 
        description="List of errors encountered during operation"
    )
    operation_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(pytz.utc),
        description="Timestamp when the operation was completed (UTC)"
    )
    export_details: Dict = Field(
        default_factory=dict,
        description="Details about the export operation"
    )
    import_details: Dict = Field(
        default_factory=dict,
        description="Details about the import operation"
    )
    reference_export_details: Dict = Field(
        default_factory=dict,
        description="Details about the reference export from MySQL"
    )
    reference_import_details: Dict = Field(
        default_factory=dict,
        description="Details about the reference import to MySQL"
    )
