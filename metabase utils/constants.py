"""
Constants for Metabase export/import operations
"""

from api.app.utils.metabase.enums import (
    MetabaseScopeFlag, 
    MetabaseDisplayType,
    MetabaseFileExtensions,
    MetabaseDirectoryNames,
    MetabaseFileNames
)


class MetabaseConstants:
    """Constants used in Metabase operations"""
    
    # API Endpoints
    COLLECTION_ENDPOINT = "/api/collection"
    DASHBOARD_ENDPOINT = "/api/dashboard"
    CARD_ENDPOINT = "/api/card"

    # Serialization endpoints
    SERIALIZATION_EXPORT_ENDPOINT = "/api/ee/serialization/export"
    SERIALIZATION_IMPORT_ENDPOINT = "/api/ee/serialization/import"
    
    # Default values
    DEFAULT_COLLECTION_NAME = "Dashboard para Embeber"
    DEFAULT_COLLECTION_DESCRIPTION = "Colección para dashboards embebidos"
    DEFAULT_SCOPE_FLAG = MetabaseScopeFlag.INSTITUTION.value
    DEFAULT_DISPLAY_TYPE = MetabaseDisplayType.TABLE.value
    DEFAULT_CREATED_BY = "system"
    
    # Timeouts
    REQUEST_TIMEOUT = 3600
    CONNECTION_TIMEOUT = 10

    
    
    # HTTP Status Codes
    HTTP_OK = 200
    HTTP_NO_CONTENT = 204
    HTTP_BAD_REQUEST = 400
    HTTP_NOT_FOUND = 404
    HTTP_INTERNAL_SERVER_ERROR = 500
    
    # Error messages from enums
    ERROR_MISSING_CONFIG = "Missing Metabase environment configuration"
    ERROR_CONNECTION_FAILED = "Failed to connect to Metabase"
    ERROR_MISSING_CARDS = "Missing Cards referenced in serialization"
    ERROR_VALIDATION_FAILED = "Serialization validation failed"
    ERROR_DEPENDENCY_FAILED = "Dependency validation failed"
    
    # File and directory constants
    CARDS_DIR = MetabaseDirectoryNames.CARDS.value
    DASHBOARDS_DIR = MetabaseDirectoryNames.DASHBOARDS.value
    COLLECTIONS_DIR = MetabaseDirectoryNames.COLLECTIONS.value
    LOGS_TMP_DIR = MetabaseDirectoryNames.LOGS_TMP.value
    EXPORT_LOG_FILE = MetabaseFileNames.EXPORT_LOG.value
    
    # File extensions
    YAML_EXT = MetabaseFileExtensions.YAML.value
    YML_EXT = MetabaseFileExtensions.YML.value
    TAR_GZ_EXT = MetabaseFileExtensions.TAR_GZ.value
    
    # Common strings
    UNKNOWN_ITEM = "Unknown"
    NONE_VALUE = "None"
    SYSTEM_USER = "system"
    
    # Content type
    GZIP_CONTENT_TYPE = "application/gzip"
    
    # Chunk size for file operations
    FILE_CHUNK_SIZE = 8192
    
    # String patterns
    CARD_PREFIX = "card__"
    EXPORT_PREFIX = "export-"
    FILENAME_PARAM = "filename="
    
    # Log messages
    LOG_STARTING_EXPORT = "Starting Cloud to Cloud export/import process with serialization"
    LOG_EXPORT_CONTENT = "Step 1: Exporting content from source Metabase Cloud"
    LOG_EXPORT_REFERENCE = "Step 2: Exporting reference from MySQL database"
    LOG_IMPORT_CONTENT = "Step 3: Importing content to target Metabase Cloud"
    LOG_IMPORT_REFERENCE = "Step 4: Importing reference to MySQL database"
    LOG_CLEANUP_TEMP = "Cleaned up temporary directory"
    LOG_COLLECTION_CLEARED = "Cleared existing items from collection"
    LOG_COLLECTION_CREATED = "Created new collection"
    LOG_COLLECTION_UPDATED = "Updated existing collection"

    
# Constants for Cloud to Cloud export/import operations
MISSING_CARD_ID = "gtG6lBdjJi_HmPm1uL1xG"
PROBLEMATIC_CARD_ID = "DgMxSW9ybWJ2Ll_bxZMYh"
DATASET_REPLACEMENTS = [
    ("STAGING VA DEV", "Prod_Data"),
    ("dev_data", "prod_data"),
    ("dev_dashboards", "prod_dashboards"),
]

