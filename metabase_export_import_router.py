"""
Router for Metabase Cloud to Cloud export/import operations
"""

import logging
from fastapi import APIRouter, HTTPException, status, Request, Query
from fastapi.responses import JSONResponse


from api.app.schema.metabase_export_import_schema import (
    CloudToCloudRequest,
    CloudToCloudResponse,
)
from api.app.service.metabase.metabase_export_import_service_re import MetabaseExportImportService
from api.app.utils.settings import Settings

router = APIRouter()
metabase_managers = Settings.dashboards_managers  # Reuse existing dashboard managers permissions


@router.post(
    "/metabase/cloud-to-cloud/",
    tags=["metabase"],
    status_code=status.HTTP_200_OK,
    response_model=CloudToCloudResponse,
    summary="Export/Import collections using Metabase serialization (Cloud to Cloud)",
    description="""
    Export/Import collections between Metabase environments using Metabase serialization.
    
    **Quick Start:** Just provide `collection_id` (e.g., "30") and the system will handle everything automatically using environment variables.
    
    This endpoint performs a complete 4-step process:
    
    **Step 1: Export content from source Metabase Cloud**
    - Uses Metabase serialization to export collections with all dependencies
    - Exports subcollections, dashboards, questions, and models
    
    **Step 2: Export reference from MySQL database**
    - Exports dashboard references from your MySQL database
    - Includes entity_id, metabase_dashboard_id, and collection_id mappings
    
    **Step 3: Import content to target Metabase Cloud**
    - Uses Metabase serialization to import the exported content
    - Overwrites existing collections if overwrite_existing=true
    - Maintains entity ID relationships
    
    **Step 4: Import reference to MySQL database**
    - Updates MySQL dashboard references with new entity IDs
    - Creates new dashboard entries for imported dashboards
    - Maintains referential integrity
    
    **Environment Configuration (Automatic):**
    - Source: Development Metabase Cloud (uses METABASE_SITE_URL, METABASE_API_KEY)
    - Target: Production Metabase Local (uses METABASE_PROD_SITE_URL, METABASE_PROD_API_KEY)
    - DEV API: Uses DEV_API_URL, DEV_API_USERNAME, DEV_API_PASSWORD
    - LOCAL API: Uses LOCAL_API_USERNAME, LOCAL_API_PASSWORD
    
    **Example Request:**
    ```json
    {
        "collection_id": "30",
        "overwrite_existing": true,
        "include_database_connection": false
    }
    ```
    
    You can avoid 30s timeouts by running the process asynchronously:
    - Use query param `async_job=true` to start Step 1 (export) in background
    - The API returns 202 with a `job_id` and a `poll_url` to check status
    - When the job is completed, continue with POST /metabase/cloud-to-cloud/import

    **Note:** This endpoint uses Metabase API serialization endpoints. Requires Pro or Enterprise Metabase plans.
    Requires dashboard management permissions.
    """
)
async def export_import_cloud_to_cloud(
    request: CloudToCloudRequest,
    http_request: Request,
    async_job: bool = Query(
        default=False,
        description="Run Step 1 (export) asynchronously. Returns 202 with job_id to poll status.",
        example=True,
    ),
):
    """
    Export/Import dashboards using environment variables
    
    Args:
        request: Cloud to Cloud request parameters
        http_request: HTTP request object to access headers
        current_user: Authenticated user with dashboard management permissions
        
    Returns:
        CloudToCloudResponse: Results of the export/import operation
        
    Raises:
        HTTPException: If the operation fails or user lacks permissions
    """
    try:
                
        # Async mode to avoid 30s timeout: start FULL FLOW job and return 200 with job_id
        if async_job:
            service = MetabaseExportImportService()
            job = await service.start_full_flow_job(request)
            job_id = job.get("job_id")
            base = ""  # relative URLs
            job.update({
                "message": "Proceso iniciado",
                "poll_url": f"{base}/metabase/cloud-to-cloud/status/{job_id}",
                "next_step_hint": "Consulta el estado hasta 'completed'."
            })
            # Return 200 OK with process started semantics (bypass response_model validation)
            return JSONResponse(content=job, status_code=status.HTTP_200_OK)

        # Initialize service and perform operation (synchronous end-to-end)
        service = MetabaseExportImportService()
        result = await service.export_import_dashboards_cloud_to_cloud(request=request)
        logging.info(
            f"Cloud to Cloud operation completed successfully. Exported: {result.exported_count}, Imported: {result.imported_count}"
        )
        return result
    except Exception as exc:
        logging.error(f"Unexpected error in Cloud to Cloud operation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to perform Cloud to Cloud operation: {str(exc)}"
        )


# (Cleaned) Only general POST and full-flow status GET are exposed


@router.get(
    "/metabase/cloud-to-cloud/status/{job_id}",
    tags=["metabase"],
    status_code=status.HTTP_200_OK,
    summary="Get full flow job status",
)
async def metabase_full_flow_status(job_id: str):
    try:
        service = MetabaseExportImportService()
        status_obj = service.get_full_flow_job_status(job_id)
        if not status_obj:
            raise HTTPException(status_code=404, detail="job_id not found")
        return status_obj
    except HTTPException:
        raise
    except Exception as exc:
        logging.error(f"Error getting export job status: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))


@router.post(
    "/metabase/reference/export-import",
    tags=["metabase"],
    status_code=status.HTTP_200_OK,
    summary="Start async job: export and then import references (Steps 2 & 4)",
    description="Starts a background job that exports references to YAML and then imports them into MySQL. Returns job_id to poll status."
)
async def start_reference_flow():
    try:
        service = MetabaseExportImportService()
        job = await service.start_reference_flow_job()
        job_id = job.get("job_id")
        base = ""
        job.update({
            "message": "Proceso de referencias iniciado",
            "poll_url": f"{base}/metabase/reference/export-import/status/{job_id}",
        })
        return JSONResponse(content=job, status_code=status.HTTP_200_OK)
    except Exception as exc:
        logging.error(f"Unexpected error starting reference flow: {exc}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


@router.get(
    "/metabase/reference/export-import/status/{job_id}",
    tags=["metabase"],
    status_code=status.HTTP_200_OK,
    summary="Get status for the async reference flow job",
)
async def get_reference_flow_status(job_id: str):
    try:
        service = MetabaseExportImportService()
        status_obj = service.get_reference_flow_job_status(job_id)
        if not status_obj:
            raise HTTPException(status_code=404, detail="job_id not found")
        return status_obj
    except HTTPException:
        raise
    except Exception as exc:
        logging.error(f"Error getting reference flow job status: {exc}")
        raise HTTPException(status_code=500, detail=str(exc))