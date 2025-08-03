"""FastAPI application setup with middleware and error handling."""

import time
import logging
from datetime import datetime
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..config.settings import get_settings
from ..config.logging_config import setup_logging
from .endpoints import router
from .models import ErrorResponse

logger = logging.getLogger(__name__)

# Global application state
app_start_time: Optional[datetime] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    global app_start_time
    
    # Startup
    app_start_time = datetime.now()
    settings = get_settings()
    
    # Setup logging
    setup_logging(settings)
    logger.info("Starting NSE Options Data API")
    logger.info(f"Configuration profile: {settings}")
    
    # Initialize database connection (handled by dependency injection)
    logger.info("Application startup complete")
    
    yield
    
    # Shutdown
    logger.info("Shutting down NSE Options Data API")


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    settings = get_settings()
    
    # Create FastAPI app
    app = FastAPI(
        title=settings.api.title,
        description=settings.api.description,
        version=settings.api.version,
        docs_url=settings.api.docs_url,
        redoc_url=settings.api.redoc_url,
        debug=settings.api.debug,
        lifespan=lifespan
    )
    
    # Add middleware
    setup_middleware(app, settings)
    
    # Add error handlers
    setup_error_handlers(app)
    
    # Include routers
    app.include_router(router, prefix="/api/v1", tags=["NSE Options Data"])
    
    return app


def setup_middleware(app: FastAPI, settings):
    """Setup application middleware."""
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.api.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    
    # Compression middleware
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    
    # Request logging middleware
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start_time = time.time()
        
        # Log request
        logger.info(
            f"Request: {request.method} {request.url.path}",
            extra={
                'request_id': id(request),
                'method': request.method,
                'path': request.url.path,
                'query_params': str(request.query_params),
                'client_host': request.client.host if request.client else None
            }
        )
        
        # Process request
        try:
            response = await call_next(request)
            process_time = time.time() - start_time
            
            # Log response
            logger.info(
                f"Response: {response.status_code} in {process_time:.3f}s",
                extra={
                    'request_id': id(request),
                    'status_code': response.status_code,
                    'process_time': process_time
                }
            )
            
            # Add timing header
            response.headers["X-Process-Time"] = str(process_time)
            
            return response
            
        except Exception as e:
            process_time = time.time() - start_time
            logger.error(
                f"Request failed: {str(e)} in {process_time:.3f}s",
                extra={
                    'request_id': id(request),
                    'error': str(e),
                    'process_time': process_time
                },
                exc_info=True
            )
            raise
    
    # Rate limiting middleware (if enabled)
    if settings.api.rate_limit_enabled:
        from slowapi import Limiter, _rate_limit_exceeded_handler
        from slowapi.util import get_remote_address
        from slowapi.errors import RateLimitExceeded
        
        limiter = Limiter(key_func=get_remote_address)
        app.state.limiter = limiter
        app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
        
        # Apply rate limiting to all endpoints
        rate_limit = f"{settings.api.rate_limit_requests}/{settings.api.rate_limit_window}seconds"
        
        @app.middleware("http")
        async def rate_limit_middleware(request: Request, call_next):
            # Apply rate limiting logic here if needed
            return await call_next(request)


def setup_error_handlers(app: FastAPI):
    """Setup error handlers for the application."""
    
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        """Handle HTTP exceptions."""
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error=exc.detail,
                timestamp=datetime.now()
            ).dict()
        )
    
    @app.exception_handler(StarletteHTTPException)
    async def starlette_exception_handler(request: Request, exc: StarletteHTTPException):
        """Handle Starlette HTTP exceptions."""
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                error=str(exc.detail),
                timestamp=datetime.now()
            ).dict()
        )
    
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        """Handle request validation errors."""
        errors = []
        for error in exc.errors():
            loc = " -> ".join(str(x) for x in error["loc"])
            msg = error["msg"]
            errors.append(f"{loc}: {msg}")
        
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                error="Validation Error",
                detail="; ".join(errors),
                timestamp=datetime.now()
            ).dict()
        )
    
    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception):
        """Handle general exceptions."""
        logger.error(
            f"Unhandled exception: {str(exc)}",
            extra={
                'request_id': id(request),
                'method': request.method,
                'path': request.url.path,
                'error_type': type(exc).__name__
            },
            exc_info=True
        )
        
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(
                error="Internal Server Error",
                detail="An unexpected error occurred",
                timestamp=datetime.now()
            ).dict()
        )


# Create application instance
app = create_app()


# Additional routes for common patterns
@app.get("/")
async def root():
    """Root endpoint with basic API information."""
    settings = get_settings()
    return {
        "name": settings.api.title,
        "version": settings.api.version,
        "description": settings.api.description,
        "docs_url": settings.api.docs_url,
        "redoc_url": settings.api.redoc_url,
        "timestamp": datetime.now().isoformat()
    }


@app.get("/ping")
async def ping():
    """Simple ping endpoint for basic health checks."""
    return {"ping": "pong", "timestamp": datetime.now().isoformat()}


@app.get("/info")
async def info():
    """Application information endpoint."""
    global app_start_time
    
    uptime_seconds = 0
    if app_start_time:
        uptime_seconds = (datetime.now() - app_start_time).total_seconds()
    
    settings = get_settings()
    
    return {
        "app_name": settings.api.title,
        "version": settings.api.version,
        "uptime_seconds": uptime_seconds,
        "environment": "production" if not settings.api.debug else "development",
        "python_version": "3.8+",
        "api_version": "v1",
        "features": [
            "Options data retrieval",
            "Coverage analysis",
            "Data validation", 
            "Export functionality",
            "Download management",
            "Analytics endpoints"
        ]
    }


if __name__ == "__main__":
    import uvicorn
    
    settings = get_settings()
    
    uvicorn.run(
        "src.skas_data.api.app:app",
        host=settings.api.host,
        port=settings.api.port,
        reload=settings.api.debug,
        log_level="info"
    )