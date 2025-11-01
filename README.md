# Metabase Export/Import with Content and References

Complete system to export and import Metabase collections between environments (Cloud to Cloud), including content (dashboards, questions, models) and MySQL database references.

## 📋 Table of Contents

- [General Description](#general-description)
- [Main Features](#main-features)
- [Project Structure](#project-structure)
- [Detailed Components](#detailed-components)
- [Workflow](#workflow)
- [API Endpoints](#api-endpoints)
- [Configuration](#configuration)
- [Requirements](#requirements)

## 🎯 General Description

This project provides a complete solution for migrating Metabase content between environments, using Metabase serialization APIs. The system performs a 4-step process that includes:

1. **Content export** from source Metabase Cloud (using official serialization)
2. **Reference export** from development MySQL database
3. **Content import** to target Metabase Cloud
4. **Reference import** to production MySQL database

The system automatically handles:
- Validation and cleanup of missing dependencies
- Replacement of dataset names between environments
- Entity ID mapping
- Asynchronous processing for long operations
- Temporary file cleanup

## ✨ Main Features

### 1. Cloud to Cloud Export/Import
- Exports complete collections with all their dependencies (dashboards, questions, models, subcollections)
- Uses official Metabase serialization API (requires Pro or Enterprise plan)
- Supports overwriting existing collections
- Includes or excludes database connections based on configuration

### 2. MySQL Reference Management
- Exports dashboard references from development MySQL via API
- Imports updated references to production MySQL
- Maintains referential integrity between environments
- Updates mappings for `entity_id`, `metabase_dashboard_id`, and `collection_id`

### 3. Automatic Validation and Cleanup
- Validates serialization file integrity before importing
- Detects and fixes missing dependencies (Cards not included)
- Removes references to Cards that don't exist in the export
- Automatically replaces dataset names (dev → prod)
- Cleans unused Cards from serialization

### 4. Asynchronous Processing
- Supports synchronous execution (for fast operations)
- Supports asynchronous execution with status polling (to avoid timeouts)
- In-memory job system to track progress

## 🔧 Detailed Components

### 1. `metabase_export_import_router.py`

FastAPI router that exposes the main system endpoints.

**Endpoints:**
- `POST /metabase/cloud-to-cloud/` - Executes the complete export/import flow
- `GET /metabase/cloud-to-cloud/status/{job_id}` - Queries async job status
- `POST /metabase/reference/export-import` - Executes only the reference flow
- `GET /metabase/reference/export-import/status/{job_id}` - Queries reference job status

**Features:**
- Automatic documentation with OpenAPI/Swagger
- Permission validation (requires dashboard management permissions)
- Support for synchronous and asynchronous execution
- Error handling with appropriate HTTP responses

### 2. `metabase_export_import_service_re.py`

Main service that orchestrates the entire export/import process.

**Main Methods:**

- **`export_import_dashboards_cloud_to_cloud()`**: Executes the complete 4-step flow
- **`start_full_flow_job()`**: Starts the complete flow asynchronously
- **`export_content()`**: Step 1 - Exports content from Metabase Cloud
- **`export_reference()`**: Step 2 - Exports references from MySQL
- **`import_content()`**: Step 3 - Imports content to Metabase Cloud
- **`import_reference()`**: Step 4 - Imports references to MySQL

**Functionalities:**
- Source and target configuration management (from environment variables or request)
- Coordination between different services
- Entity ID mapping creation
- Temporary file cleanup
- Error handling and detailed logging

### 3. `serialization_service.py`

Service specialized in handling Metabase serialization operations.

**Functionalities:**
- **`_extract_filename_from_headers()`**: Extracts filename from HTTP headers
- **`_extract_dashboard_info_from_archive()`**: Extracts dashboard information from the .tar.gz file
- **`_extract_card_errors_from_text()`**: Extracts Card errors from import responses
- **`_determine_export_target()`**: Determines what to export based on request parameters
- **`_call_metabase_export_api()`**: Calls Metabase export API
- **`_call_metabase_import_api()`**: Calls Metabase import API

**Export Process:**
1. Calls Metabase endpoint `/api/ee/serialization/export`
2. Downloads the .tar.gz file with streaming
3. Saves the file to `logs/tmp/`
4. Extracts dashboard information from the file
5. Returns export metadata

**Import Process:**
1. Validates that the .tar.gz file exists
2. Sends the file to Metabase endpoint `/api/ee/serialization/import`
3. Analyzes the response to detect errors and warnings
4. Returns import result

### 4. `metabase_reference.py`

Service to handle reference export/import from/to MySQL.

**Functionalities:**

**Reference Export:**
- **`_authenticate_api()`**: Authenticates with development API using username/password
- **`_call_dev_api_export()`**: Calls development API export endpoint
- Gets a YAML file with dashboard references from MySQL

**Reference Import:**
- **`_find_latest_yaml_file_in_logs_temp()`**: Finds the latest exported YAML file
- **`_create_upload_file_from_path()`**: Creates an UploadFile object from file path
- **`import_latest_yaml_file()`**: Imports references using `dashboard_service.dashboards_import()`

**File Management:**
- **`_save_yaml_to_temp()`**: Saves YAML files to `logs/temp/` with timestamp
- **`_load_yaml_from_logs_temp()`**: Loads YAML files from `logs/temp/`
- **`_count_dashboards_in_yaml()`**: Counts dashboards in YAML files

### 5. `metabase_map.py`

Service to map entities between export and import.

**Functionalities:**
- **`_create_entity_id_mapping()`**: Creates entity ID mapping between source and target
- **`_save_yaml_to_logs_temp()`**: Saves YAML files with timestamps

**Important Note:** Entity IDs in Metabase are unique and persistent. They don't change during import, so the mapping mainly tracks the import status of each entity.

### 6. `metabase_clean.py`

Service to validate, clean, and fix serialization files before importing.

**Validation:**
- **`_validate_serialization_integrity()`**: Validates the .tar.gz file structure
  - Counts Cards, dashboards, and collections
  - Detects missing dependencies (Cards referenced but not included)
  - Generates validation report with errors and warnings

**Cleanup and Correction:**
- **`_rewrite_serialization_archive()`**: Processes the complete file:
  - Extracts the .tar.gz file
  - Applies dataset name replacements (dev → prod)
  - Validates and fixes dependencies
  - Repackages the file

**Dependency Correction:**
- **`_validate_and_fix_dependencies()`**: Validates and fixes missing dependencies:
  - Collects all available Cards in the export
  - Reviews dashboards and removes references to missing Cards
  - Reviews collections and removes items referencing missing Cards
  - Cleans internal Card dependencies
  - Removes unused Cards

**Specific Methods:**
- **`_fix_dashboard_dependencies()`**: Removes dashcards that reference missing Cards
- **`_fix_collection_dependencies()`**: Removes collection items that reference missing Cards
- **`_fix_card_internal_dependencies()`**: Cleans internal references in Cards (source-table, joins, etc.)
- **`_remove_unused_card_files()`**: Removes YAML files of unreferenced Cards

**Automatic Replacements:**
The system applies the following replacements in dataset names:
- `"STAGING VA DEV"` → `"Prod_Data"`
- `"dev_data"` → `"prod_data"`
- `"dev_dashboards"` → `"prod_dashboards"`

### 7. `metabase_export_import_schema.py`

Pydantic schemas for request and response validation.

**`CloudToCloudRequest`:**
- `collection_id`: Collection ID to export/import
- `collection_name`: Specific collection name (optional)
- `entity_id`: Collection entity ID (optional)
- `dashboard_name`: Specific dashboard name (optional)
- `dashboard_id`: Specific dashboard ID (optional)
- `operation_type`: Operation type (default: "export_import")
- `source_metabase_url`: Source Metabase URL (uses environment variable if not provided)
- `source_metabase_api_key`: Source Metabase API key (uses environment variable if not provided)
- `target_metabase_url`: Target Metabase URL (uses environment variable if not provided)
- `target_metabase_api_key`: Target Metabase API key (uses environment variable if not provided)
- `overwrite_existing`: Whether to overwrite existing collections (default: true)
- `include_database_connection`: Whether to include DB connections in export (default: false)

**`CloudToCloudResponse`:**
- `status`: Operation status (success/failure)
- `exported_count`: Number of exported items
- `imported_count`: Number of imported items
- `entity_id_mapping`: Entity ID mapping with import status
- `errors`: List of errors encountered
- `operation_timestamp`: Timestamp when operation completed (UTC)
- `export_details`: Export operation details
- `import_details`: Import operation details
- `reference_export_details`: Reference export details
- `reference_import_details`: Reference import details

### 8. `metabase utils/`

#### `constants.py`
Defines constants used throughout the system:
- Metabase API endpoints
- Timeouts and default values
- HTTP status codes
- Error and log messages
- Dataset name replacements
- Problematic Card IDs

#### `enums.py`
Defines enumerations for:
- Response statuses (`MetabaseResponseStatus`)
- Item types (`MetabaseItemType`)
- Entity statuses (`MetabaseEntityStatus`)
- Scope flags (`MetabaseScopeFlag`)
- Display types (`MetabaseDisplayType`)
- Error messages (`MetabaseErrorMessages`)
- File extensions (`MetabaseFileExtensions`)
- Directory names (`MetabaseDirectoryNames`)
- HTTP methods (`MetabaseHTTPMethods`)

#### `responses.py`
Defines response classes:
- **`MetabaseResponse`**: Base class for all responses
- **`ExportResponse`**: Specific response for export operations
- **`ImportResponse`**: Specific response for import operations

## 🔄 Workflow

### Complete Flow (Cloud to Cloud)

```
1. User sends POST /metabase/cloud-to-cloud/
   └─> Request: {collection_id: "30", overwrite_existing: true}
       │
       ├─> Step 1: Export Content
       │   └─> Metabase API call: /api/ee/serialization/export
       │       └─> Downloads .tar.gz file → logs/tmp/
       │           └─> Extracts dashboard information
       │
       ├─> Step 2: Export References
       │   └─> Authenticates with DEV API
       │       └─> GET /export-dashboards/
       │           └─> Saves YAML → logs/temp/
       │
       ├─> Step 3: Import Content
       │   └─> Validates and cleans .tar.gz file
       │       └─> Metabase API call: /api/ee/serialization/import
       │           └─> Analyzes response (errors, warnings)
       │
       └─> Step 4: Import References
           └─> Finds latest YAML in logs/temp/
               └─> dashboard_service.dashboards_import()
                   └─> Updates MySQL

2. Response with complete results
   └─> CloudToCloudResponse {
         status: "success",
         exported_count: 5,
         imported_count: 5,
         entity_id_mapping: {...},
         errors: [],
         ...
       }
```

### Asynchronous Flow

```
1. User sends POST /metabase/cloud-to-cloud/?async_job=true
   └─> Returns immediately:
       {
         job_id: "uuid",
         status: "running",
         poll_url: "/metabase/cloud-to-cloud/status/{job_id}"
       }

2. Process runs in background

3. User queries status:
   GET /metabase/cloud-to-cloud/status/{job_id}
   └─> Returns:
       {
         status: "completed" | "running" | "failed",
         result: {...},
         error: null
       }
```

### Reference Flow (Steps 2 & 4 Only)

```
1. User sends POST /metabase/reference/export-import
   └─> Executes in background:
       ├─> Step 2: Export references from MySQL DEV
       └─> Step 4: Import references to MySQL PROD

2. User queries status:
   GET /metabase/reference/export-import/status/{job_id}
```

## 📡 API Endpoints

### `POST /metabase/cloud-to-cloud/`

Executes the complete export/import flow between Metabase environments.

**Query Parameters:**
- `async_job` (bool, optional): Whether to execute asynchronously (default: false)

**Request Body:**
```json
{
  "collection_id": "30",
  "overwrite_existing": true,
  "include_database_connection": false
}
```

**Response (Synchronous):**
```json
{
  "status": "success",
  "exported_count": 5,
  "imported_count": 5,
  "entity_id_mapping": {
    "123": {
      "status": "imported",
      "entity_id": "123",
      "imported_at": "2024-01-01T12:00:00Z",
      "item_type": "dashboard"
    }
  },
  "errors": [],
  "operation_timestamp": "2024-01-01T12:00:00Z",
  "export_details": {...},
  "import_details": {...},
  "reference_export_details": {...},
  "reference_import_details": {...}
}
```

**Response (Asynchronous - 200 OK):**
```json
{
  "job_id": "uuid-here",
  "status": "running",
  "message": "Process started",
  "poll_url": "/metabase/cloud-to-cloud/status/{job_id}",
  "next_step_hint": "Query status until 'completed'."
}
```

### `GET /metabase/cloud-to-cloud/status/{job_id}`

Queries the status of an async job.

**Response:**
```json
{
  "status": "completed" | "running" | "failed",
  "created_at": "2024-01-01T12:00:00Z",
  "updated_at": "2024-01-01T12:05:00Z",
  "result": {
    "status": "success",
    "exported_count": 5,
    ...
  },
  "error": null
}
```

### `POST /metabase/reference/export-import`

Starts the asynchronous flow for reference export and import (Steps 2 & 4).

**Response:**
```json
{
  "job_id": "uuid-here",
  "status": "running",
  "message": "Reference process started",
  "poll_url": "/metabase/reference/export-import/status/{job_id}"
}
```

### `GET /metabase/reference/export-import/status/{job_id}`

Queries the status of the reference job.

**Response:**
```json
{
  "status": "completed",
  "created_at": "2024-01-01T12:00:00Z",
  "updated_at": "2024-01-01T12:02:00Z",
  "result": {
    "reference_export_details": {...},
    "reference_import_details": {...},
    "status": "success"
  },
  "error": null
}
```

## ⚙️ Configuration

### Required Environment Variables

The system uses environment variables for automatic configuration:

#### Metabase - Source Environment (Production/Development)
- `METABASE_PROD_SITE_URL`: Source Metabase URL
- `METABASE_PROD_API_KEY`: Source Metabase API key

#### Metabase - Target Environment (Local/Production)
- `METABASE_SITE_URL`: Target Metabase URL
- `METABASE_API_KEY`: Target Metabase API key

#### Development API (MySQL Export)
- `DEV_API_URL`: Development API URL
- `DEV_API_USERNAME`: Username for DEV API authentication
- `DEV_API_PASSWORD`: Password for DEV API authentication

#### Local API (MySQL Import)
- `LOCAL_API_USERNAME`: Username for local import

### Optional Configuration

- `METABASE_LOG_ITEM_LIMIT`: Limit of items to show in logs (default: depends on Settings)

### Temporary Files

The system creates temporary files in:
- `logs/tmp/`: Metabase serialization .tar.gz files
- `logs/temp/`: Dashboard reference YAML files

These directories are created automatically if they don't exist.

## 📦 Requirements

### Python Dependencies

The project requires the following dependencies (verify in parent project requirements file):

- `fastapi`: Web framework for endpoints
- `pydantic`: Data validation and schemas
- `requests`: HTTP client for API calls
- `pyyaml`: YAML file processing
- `pytz`: Timezone handling

### Metabase Requirements

- **Pro or Enterprise Plan**: Serialization APIs (`/api/ee/serialization/export` and `/api/ee/serialization/import`) require a Pro or Enterprise Metabase plan
- **Permissions**: User needs dashboard management permissions in both environments

### System Requirements

- Python 3.8+
- Access to both Metabase environments (source and target)
- Access to development API for reference export
- Write permissions to create `logs/tmp/` and `logs/temp/` directories

## 🔍 Important Notes

1. **Entity IDs**: Entity IDs in Metabase are unique and persistent. They don't change during import between environments.

2. **Dependencies**: The system automatically validates and fixes missing dependencies, but it's recommended to export complete collections that include all referenced Cards.

3. **Automatic Replacements**: The system automatically applies dataset name replacements. These replacements are defined in `constants.py` as `DATASET_REPLACEMENTS`.

4. **Timeouts**: Export/import operations can take time. It's recommended to use asynchronous mode (`async_job=true`) for large operations.

5. **Cleanup**: Temporary files are kept in `logs/tmp/` and `logs/temp/` to facilitate diagnosis. They can be manually cleaned after validating operations.

6. **Problematic Cards**: The system has special logic to handle specific problematic Cards (see `constants.py`). These Cards are automatically cleaned during the validation process.

## 🐛 Error Handling

The system handles errors at multiple levels:

1. **Configuration Validation**: Verifies that all necessary environment variables are configured
2. **File Validation**: Validates that serialization files have the correct structure
3. **Dependency Validation**: Detects and fixes missing dependencies before importing
4. **API Error Handling**: Captures and reports errors from Metabase and MySQL APIs
5. **Detailed Logging**: Records all process steps to facilitate diagnosis

Errors are returned in the response with specific details about what failed and at which step of the process.

## 📝 Logging

The system uses Python logging to record:
- Start and end of each process step
- Export/import information
- Warnings about missing dependencies
- Detailed errors with stack traces
- Debug information for specific Cards

Logs can be configured through Python's standard logging system.

---

**Developed for**: Metabase content migration between environments with reference preservation and automatic validation.
