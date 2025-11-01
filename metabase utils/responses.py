"""
Response classes for Metabase operations
"""

from typing import Dict, Any, Optional
from api.app.utils.metabase.enums import MetabaseResponseStatus


class MetabaseResponse:
    """Base response class for Metabase operations"""
    
    @classmethod
    def success(cls, data: Optional[Dict[str, Any]] = None, message: Optional[str] = None) -> 'MetabaseResponse':
        """Create success response"""
        return cls(MetabaseResponseStatus.SUCCESS, data=data, message=message)
    
    @classmethod
    def error(cls, error: str, data: Optional[Dict[str, Any]] = None) -> 'MetabaseResponse':
        """Create error response"""
        return cls(MetabaseResponseStatus.ERROR, data=data, error=error)
    
    @classmethod
    def failed(cls, error: str, data: Optional[Dict[str, Any]] = None) -> 'MetabaseResponse':
        """Create failed response"""
        return cls(MetabaseResponseStatus.FAILED, data=data, error=error)
    
    
    def __init__(self, status: MetabaseResponseStatus, data: Optional[Dict[str, Any]] = None, 
                 error: Optional[str] = None, message: Optional[str] = None):
        self.status = status.value
        self.data = data or {}
        self.error = error
        self.message = message
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert response to dictionary"""
        response = {
            "status": self.status,
            "data": self.data
        }
        
        if self.error:
            response["error"] = self.error
        
        if self.message:
            response["message"] = self.message
        
        return response
    



class ExportResponse(MetabaseResponse):
    """Response for export operations"""
    
    def __init__(self, status: MetabaseResponseStatus, exported_count: int = 0, 
                 exported_items: Optional[Dict[str, Any]] = None, **kwargs):
        super().__init__(status, **kwargs)
        self.exported_count = exported_count
        self.exported_items = exported_items or {}
    
    def to_dict(self) -> Dict[str, Any]:
        response = super().to_dict()
        response.update({
            "exported_count": self.exported_count,
            "exported_items": self.exported_items
        })
        return response


class ImportResponse(MetabaseResponse):
    """Response for import operations"""
    
    def __init__(self, status: MetabaseResponseStatus, imported_count: int = 0, 
                 imported_items: Optional[Dict[str, Any]] = None, errors: Optional[list] = None, 
                 warnings: Optional[list] = None, **kwargs):
        super().__init__(status, **kwargs)
        self.imported_count = imported_count
        self.imported_items = imported_items or {}
        self.errors = errors or []
        self.warnings = warnings or []
    
    def to_dict(self) -> Dict[str, Any]:
        response = super().to_dict()
        response.update({
            "imported_count": self.imported_count,
            "imported_items": self.imported_items,
            "errors": self.errors,
            "warnings": self.warnings
        })
        return response
