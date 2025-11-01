"""
Enums for Metabase export/import operations
"""

from enum import Enum


class MetabaseResponseStatus(Enum):
    """Status values for Metabase API responses"""
    SUCCESS = "success"
    FAILED = "failed"
    ERROR = "error"


class MetabaseItemType(Enum):
    """Types of items in Metabase collections"""
    DASHBOARD = "dashboard"
    CARD = "card"
    COLLECTION = "collection"


class MetabaseEntityStatus(Enum):
    """Status of entity import/export operations"""
    IMPORTED = "imported"
    FAILED = "failed"
    SKIPPED = "skipped"
    UPDATED = "updated"


class MetabaseScopeFlag(Enum):
    """Scope flags for dashboards"""
    ATHLETE = "athlete"
    GROUP = "group"
    ATHLETE_GROUP = "athlete_group"
    INSTITUTION = "institution"


class MetabaseDisplayType(Enum):
    """Display types for cards"""
    TABLE = "table"
    BAR = "bar"
    LINE = "line"
    PIE = "pie"
    SCATTER = "scatter"
    AREA = "area"
    FUNNEL = "funnel"
    GAUGE = "gauge"
    PROGRESS = "progress"
    MAP = "map"
    PIVOT = "pivot"


class MetabaseErrorMessages(Enum):
    """Error messages for Metabase operations"""
    EXPORT_FAILED = "Export failed"
    IMPORT_FAILED = "Import failed"
    CLOUD_TO_CLOUD_FAILED = "Failed to perform Cloud to Cloud export/import"
    COLLECTION_NOT_FOUND = "Collection not found"
    ARCHIVE_NOT_FOUND = "Archive file not found for import"
    MISSING_EXPORT_DATA = "Missing export_data and no archive found in logs/tmp"
    SERIALIZATION_ERROR = "Error durante el proceso de serialización"
    CARD_READ_FAILED = "Failed to read file for Card"
    INTERNAL_SERVER_ERROR = "Error interno del servidor Metabase"
    SERIALIZATION_PROCESS_ERROR = "Error en el proceso de serialización"
    MISSING_CARDS_ERROR = "Falló por Cards faltantes en el archivo de serialización"
    VALIDATION_ERROR = "Error durante validación"
    CONTENT_NOT_FOUND = "No se encontró contenido extraíble en el archivo"
    NO_DASHBOARDS_FOUND = "No dashboards found to import"
    DASHBOARD_PROCESSING_ERROR = "Error processing dashboard"
    NOT_FOUND_IN_IMPORT = "Not found in import results"
    INVALID_FILE_FORMAT = "Invalid file format in archive"
    FILE_EXTRACTION_ERROR = "Error extracting file from archive"
    TEMP_CLEANUP_ERROR = "Error cleaning up temporary files"


class MetabaseFileExtensions(Enum):
    """File extensions used in Metabase operations"""
    YAML = ".yaml"
    YML = ".yml"
    TAR_GZ = ".tar.gz"
    LOG = ".log"


class MetabaseDirectoryNames(Enum):
    """Directory names in Metabase serialization"""
    CARDS = "cards"
    DASHBOARDS = "dashboards"
    COLLECTIONS = "collections"
    LOGS_TMP = "logs/tmp"


class MetabaseFileNames(Enum):
    """Common file names in Metabase operations"""
    EXPORT_LOG = "export.log"


class MetabaseHTTPMethods(Enum):
    """HTTP methods used in Metabase API calls"""
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"


