import requests
import base64
import urllib.parse
import json
import warnings
from datetime import datetime
from functools import wraps
from typing import Dict, Any, List, Union


class CxReportsError(RuntimeError):
    """
    Raised when a request to the CxReports API fails.

    Attributes:
        status_code (int): The HTTP status code, or None if there was no usable response.
    """
    def __init__(self, message: str, status_code: int = None):
        super().__init__(message)
        self.status_code = status_code


def _get_server_message(response) -> str:
    if response.headers.get('Content-Type', '').lower().startswith('text/html'):
        return ""
    try:
        body = response.json()
    except ValueError:
        return response.text.strip()
    if isinstance(body, dict) and body.get("error"):
        return body["error"]
    return body if isinstance(body, str) else response.text.strip()


class CxReportClientV1:
    """
    A client for interacting with the CxReport API.

    This class provides methods for fetching reports, pushing temporary data, and managing authentication tokens.

    Attributes:
        base_url (str): The base URL for the API.
        workspace_id (int): The workspace ID for the API context.
        token (str): The authentication token used for API requests.
        timeout (float): Seconds to wait for the server to respond. None waits indefinitely.
    """
    def __init__(self, base_url:str, default_workspace_id:int, token:str, timeout:float = None):
        self.url = base_url.strip().strip("/")
        self.workspace_id = default_workspace_id
        self.token = token
        self.timeout = timeout

    def __get_headers(self):
        return {
            "Authorization": f"Bearer {self.token}",
        }
    
    def __get_url_with_workspace(self, url:str, workspace_id:int = None):
        return f"{self.url}/api/v1/ws/{self.workspace_id if workspace_id == None else workspace_id}/{url}"
    
    def __get_preview_url(self, url:str, workspace_id:int = None):
        return f"{self.url}/ws/{self.workspace_id if workspace_id == None else workspace_id}/{url}"
    
    def __handle_requests_exceptions(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except requests.exceptions.HTTPError as http_err:
                message = f"HTTP error occurred: {http_err}"
                server_message = _get_server_message(http_err.response)
                if server_message:
                    message += f" - {server_message}"
                raise CxReportsError(message, http_err.response.status_code) from http_err
            except requests.exceptions.ConnectionError as conn_err:
                raise CxReportsError(f"Connection error occurred: {conn_err}") from conn_err
            except requests.exceptions.Timeout as timeout_err:
                raise CxReportsError(f"Timeout occurred: {timeout_err}") from timeout_err
            except requests.exceptions.RequestException as req_err:
                raise CxReportsError(f"An error occurred: {req_err}") from req_err
        return wrapper

    def __check_authentication(self, response):
        """
        Check if the response indicates an authentication failure.

        Args:
            response: The response object from requests.

        Raises:
            CxReportsError: If the response indicates unauthenticated access.
        """
        # Permission denials are also 401, but carry a message
        if response.status_code == 401 and not _get_server_message(response):
            raise CxReportsError("Unauthenticated.", 401)

        # With OIDC login a bad token is redirected to an HTML login page; HTML exports have Content-Disposition
        if (
            response.ok
            and response.headers.get('Content-Type', '').lower().startswith('text/html')
            and 'Content-Disposition' not in response.headers
        ):
            raise CxReportsError("Unauthenticated.", 401)

    @__handle_requests_exceptions
    def get_pdf(self, report_id: int = None, params: dict = None, workspace_id: int = None, theme: str = None, template: str = None, *, reportId: int = None):
        """
        Fetch a PDF report.

        Args:
            report_id (int): The ID of the report.
            params (Optional[Dict[str, Any]]): Optional query parameters:
                - params (dict): Report parameters
                - data (dict | list | str): JSON data to be passed to the report
                - tempDataId (int): ID of the temporary data object
                - lang (str): Preferred language of the report
                - timezone (str): Preferred timezone
                - format (str): Document format: pdf, docx, xlsx, pptx or html (default: "pdf")
                - includeAttachments (bool): Whether to zip the report and data attachments
                - accessible (bool): Whether to produce an accessible PDF (PDF/UA-1)
                - theme (str): Theme for PDF export/generation
                - template (str): Template for PDF export/generation
            workspace_id (int, optional): The workspace ID.
            theme (str, optional): Theme for PDF export/generation.
            template (str, optional): Template for PDF export/generation.
            reportId (int, deprecated): Old name for ``report_id``. Kept for backwards
                compatibility; emits a DeprecationWarning when used.

        Returns:
            bytes: The file content.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        if reportId is not None:
            warnings.warn(
                "'reportId' is deprecated; use 'report_id' instead.",
                DeprecationWarning,
                stacklevel=3,
            )
            if report_id is None:
                report_id = reportId
        if report_id is None:
            raise TypeError("get_pdf() missing required argument: 'report_id'")

        if params is None:
            params = {}
        if theme is not None:
            params["theme"] = theme
        if template is not None:
            params["template"] = template

        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"reports/{report_id}/pdf", workspace_id)
        url = self.__append_query_params(url, params)

        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.content

    @__handle_requests_exceptions
    def get_report_types(self, workspace_id:int = None):
        headers = self.__get_headers()
        url = self.__get_url_with_workspace("report-types", workspace_id)

        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.json()

    @__handle_requests_exceptions
    def get_themes(self, workspace_id: int = None):
        """
        Get the list of themes for the workspace.

        Args:
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.

        Returns:
            List[Dict[str, Any]]: A list of themes, each with code (str), name (str), and id (int).

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace("themes", workspace_id)
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json()

    @__handle_requests_exceptions
    def get_templates(self, workspace_id: int = None):
        """
        Get the list of report templates for the workspace.

        Args:
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.

        Returns:
            List[Dict[str, Any]]: A list of report templates, each with code (str), name (str), and id (int).

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace("templates", workspace_id)
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json()

    @__handle_requests_exceptions
    def get_workspaces(self):
        """
        Fetch the list of available workspaces.

        Returns:
            List[Dict[str, Any]]: A list of workspaces.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = f"{self.url}/api/v1/workspaces"
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.json()
            
    @__handle_requests_exceptions
    def get_reports(self, type: str = None, workspace_id:int = None):
        """
        Fetch the list of reports, optionally filtered by report type.

        Args:
            type (str, optional): Filter by given report type. If omitted, all reports are returned.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.

        Returns:
            List[Dict[str, Any]]: A list of reports.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace("reports", workspace_id)
        if type is not None:
            url = self.__append_query_params(url, {"type": type})
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.json()

    @__handle_requests_exceptions
    def get_report_pages(self, report_id:int, workspace_id: int = None):
        """
        Get the list of pages for a specific report.

        Args:
            report_id (int): The ID of the report.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.

        Returns:
            List[Dict[str, Any]]: A list of report pages with their metadata.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"reports/{report_id}/pages", workspace_id)
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.json()
    

    @__handle_requests_exceptions
    def post_pdf(self, report_id: int, request_body: dict = None, workspace_id: int = None):
        """
        Export a report to PDF using POST method (allows passing data in request body).

        Args:
            report_id (int): The ID of the report or report type code.
            request_body (Optional[Dict[str, Any]]): Request body containing:
                - params (dict): Report parameters
                - data (dict): JSON data to be passed to the report
                - lang (str): Preferred language of the report
                - timezone (str): Preferred timezone
                - format (str): Document format: pdf, docx, xlsx, pptx or html (default: "pdf")
                - includeAttachments (bool): Whether to zip the report and data attachments
                - accessible (bool): Whether to produce an accessible PDF (PDF/UA-1)
                - password (str): Password required to open the file (pdf, docx, xlsx, pptx)
                - allowPrinting (bool): Whether the PDF can be printed (default: allowed)
                - allowCopying (bool): Whether content can be copied from the PDF (default: allowed)
                - theme (str): Theme for PDF export/generation
                - template (str): Template for PDF export/generation
            workspace_id (int, optional): The workspace ID.

        Returns:
            bytes: The file content.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        headers["Content-Type"] = "application/json"

        url = self.__get_url_with_workspace(f"reports/{report_id}/pdf", workspace_id)

        if request_body is None:
            request_body = {}

        if "format" not in request_body:
            request_body["format"] = "pdf"

        response = requests.post(url, headers=headers, json=request_body, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.content
    
    @__handle_requests_exceptions
    def start_report_export(self, report_id: int, request_body: dict = None, workspace_id: int = None):
        """
        Start asynchronous report generation.

        Args:
            report_id (int): The ID of the report or report type code.
            request_body (Optional[Dict[str, Any]]): Request body containing:
                - params (dict): Report parameters
                - data (dict): JSON data to be passed to the report
                - lang (str): Preferred language of the report
                - timezone (str): Preferred timezone
                - format (str): Document format: pdf, docx, xlsx, pptx or html (default: "pdf")
                - includeAttachments (bool): Whether to zip the report and data attachments
                - accessible (bool): Whether to produce an accessible PDF (PDF/UA-1)
                - excludePages (list[int]): IDs of the pages to exclude, from get_report_pages
                - tempDataId (int): ID of the temporary data object
                - theme (str): Theme for PDF export/generation
                - template (str): Template for PDF export/generation
            workspace_id (int, optional): The workspace ID.

        Returns:
            Dict[str, Any]: Response containing temporaryFileId for polling status.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        headers["Content-Type"] = "application/json"

        url = self.__get_url_with_workspace(f"reports/{report_id}/export", workspace_id)

        if request_body is None:
            request_body = {}

        if "format" not in request_body:
            request_body["format"] = "pdf"

        response = requests.post(url, headers=headers, json=request_body, timeout=self.timeout)

        self.__check_authentication(response)
        if response.status_code != 202:
            response.raise_for_status()

        return response.json()

    @__handle_requests_exceptions
    def get_jobs(self, workspace_id: int = None):
        """
        Get the list of all jobs in the workspace.
    
        Args:
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.
    
        Returns:
            List[Dict[str, Any]]: A list of jobs with their configurations and metadata.
    
        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"jobs", workspace_id)
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json()
    
    @__handle_requests_exceptions
    def start_job_run(self, job_id: int, request_body: dict = None, workspace_id: int = None):
        """
        Start a new job run for the specified job.
    
        Args:
            job_id (int): The ID of the job to run.
            request_body (Optional[Dict[str, Any]]): Request body containing:
                - params (dict): Job parameters
                - data (dict): JSON data to be passed to the job
                - idempotencyKey (str): Makes the request safe to retry. Repeating a key of an
                  existing run of the same job returns that run and starts nothing. Max 255 characters.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.
    
        Returns:
            Dict[str, Any]: Response containing jobRunId for tracking the run.
    
        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        headers["Content-Type"] = "application/json"
        url = self.__get_url_with_workspace(f"jobs/{job_id}/runs", workspace_id)
        if request_body is None:
            request_body = {}
        response = requests.post(url, headers=headers, json=request_body, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json()
    
    @__handle_requests_exceptions
    def get_job_run_status(self, job_id: int, run_id: int, workspace_id: int = None):
        """
        Get the status of a specific job run.
    
        Args:
            job_id (int): The ID of the job.
            run_id (int): The ID of the job run.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.
    
        Returns:
            Dict[str, Any]: Job run status information including:
                - finished (bool): Whether the job run has completed. Stays false while entries await review.
                - cancelled (bool): Whether the job run was cancelled
                - entries (int): Total number of entries
                - status (dict): Breakdown of entry statuses (queued, review, completed, errors,
                  cancelled, expired)
    
        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"jobs/{job_id}/runs/{run_id}/status", workspace_id)
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json()
    
    @__handle_requests_exceptions
    def get_job_run_entries(self, job_id: int, run_id: int, status: Union[str, List[str]] = None, failure: Union[str, List[str]] = None, offset: int = 0, limit: int = 100, workspace_id: int = None):
        """
        Get a page of the entries of a job run, optionally filtered.

        Args:
            job_id (int): The ID of the job.
            run_id (int): The ID of the job run.
            status (str | List[str], optional): Only entries with these statuses: queued, review,
                completed, failed, cancelled, expired.
            failure (str | List[str], optional): Only entries with these failures: generation,
                delivery, partial-delivery.
            offset (int): Number of entries to skip.
            limit (int): Maximum number of entries to return, 1 to 1000.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.

        Returns:
            Dict[str, Any]: total (int) and entries (list), each with id, name, status, failure and deliveries.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"jobs/{job_id}/runs/{run_id}/entries", workspace_id)
        params = {"status": status, "failure": failure, "offset": offset, "limit": limit}
        response = requests.get(url, headers=headers, params=params, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json()

    @__handle_requests_exceptions
    def cancel_job_run(self, job_id: int, run_id: int, workspace_id: int = None):
        """
        Cancel a job run. Entries that have not started are skipped; one already being generated finishes.

        Args:
            job_id (int): The ID of the job.
            run_id (int): The ID of the job run.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"jobs/{job_id}/runs/{run_id}/cancel", workspace_id)
        response = requests.post(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

    @__handle_requests_exceptions
    def get_run_review_document(self, job_id: int, run_id: int, workspace_id: int = None):
        """
        Generate a review document for entries that require review in a job run.
    
        This is typically used when a job has reviewRequired=true and there are entries
        with status 'review' that need to be examined before delivery.
    
        Args:
            job_id (int): The ID of the job.
            run_id (int): The ID of the job run.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.
    
        Returns:
            Dict[str, Any]: Response containing temporaryFileId for downloading the review document.
    
        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"jobs/{job_id}/runs/{run_id}/generate-review-document", workspace_id)
        response = requests.post(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json()
    
    @__handle_requests_exceptions
    def deliver_job_run_entries(self, job_id: int, run_id: int, workspace_id: int = None, entry_ids: List[int] = None):
        """
        Deliver the entries of a job run that are not delivered yet, after review or to retry failed deliveries.

        Safe to call again: entries already delivered or being delivered are left alone.

        Args:
            job_id (int): The ID of the job.
            run_id (int): The ID of the job run.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.
            entry_ids (List[int], optional): Only deliver these entries, at most 10000. If not
                provided, delivers the whole run.

        Returns:
            Dict[str, Any]: What was queued and skipped: entries, queued, deliveriesQueued, inProgress,
                delivered, skipped and, when nothing was queued, message. None if the server is an
                older version that returns no result.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"jobs/{job_id}/runs/{run_id}/deliver", workspace_id)
        request_body = None if entry_ids is None else {"entryIds": entry_ids}
        response = requests.post(url, headers=headers, json=request_body, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()
        return response.json() if response.content else None
    
    @__handle_requests_exceptions
    def create_auth_token(self):
        """
        Create a new authentication token.

        Returns:
            Dict[str, Any]: The new authentication token details.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = f"{self.url}/api/v1/nonce-tokens"
        response = requests.post(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.json()

    @__handle_requests_exceptions
    def push_temporary_data(self, data:dict, workspace_id: int = None, expiry_date: datetime = None):
        """
        Push temporary data to the API.

        Args:
            data (Dict[str, Any]): The data to be pushed.
            workspace_id (int, optional): The workspace ID. If not provided, uses the default workspace.
            expiry_date (datetime, optional): When the data expires. Use a timezone-aware value. If not
                provided, the server decides.

        Returns:
            Dict[str, Any]: The response from the API.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()

        url = self.__get_url_with_workspace("temporary-data", workspace_id)
        data = {
            "content": data
        }
        if expiry_date is not None:
            data["expiryDate"] = expiry_date.isoformat()

        response = requests.post(url, headers=headers, json=data, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.json()
    
    def get_preview_url(self, report_id:int, query_params:dict = None, workspace_id:int = None):
        """
        Get the preview URL for a report.

        Args:
            report_id (int): The ID of the report.
            query_params (Optional[Dict[str, Any]]): Optional query parameters: params, data, tempDataId,
                lang, timezone, theme, template and excludePages (IDs of the pages to exclude, from
                get_report_pages).

        Returns:
            str: The preview URL.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        url = self.__get_preview_url(f"reports/{report_id}/preview", workspace_id)
        nonce_token = self.create_auth_token()['nonce']
        query_params = query_params or {}
        query_params['nonce'] = nonce_token
        url = self.__append_query_params(url, query_params)
        return url

    @__handle_requests_exceptions
    def get_export_status(self, temp_file_id: int, workspace_id: int = None):
        """
        Get the status of an asynchronous export.

        Args:
            temp_file_id (int): The temporary file ID from the export request.
            workspace_id (int, optional): The workspace ID.

        Returns:
            Dict[str, Any]: The export status information.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"exports/{temp_file_id}/status", workspace_id)
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.json()

    @__handle_requests_exceptions
    def get_export_content(self, temp_file_id: int, workspace_id: int = None):
        """
        Download the content of a completed export.

        Args:
            temp_file_id (int): The temporary file ID from the export request.
            workspace_id (int, optional): The workspace ID.

        Returns:
            bytes: The exported file content.

        Raises:
            RuntimeError: If any request or processing error occurs.
        """
        headers = self.__get_headers()
        url = self.__get_url_with_workspace(f"exports/{temp_file_id}/content", workspace_id)
        response = requests.get(url, headers=headers, timeout=self.timeout)
        self.__check_authentication(response)
        response.raise_for_status()

        return response.content

    def __append_query_params(self, url: str, query_params: Dict[str, Any]) -> str:
        """
        Append query parameters to the URL.

        Args:
            url (str): The base URL.
            query_params (Dict[str, Any]): The query parameters to append.

        Returns:
            str: The URL with query parameters attached.
        """

        if query_params is None:
            return url
        params = {}

        if 'tempDataId' in query_params and isinstance(query_params['tempDataId'], int):
            params['tempDataId'] = query_params['tempDataId']

        if 'params' in query_params and isinstance(query_params['params'], dict):
            json_params = json.dumps(query_params['params'])
            encoded_params = base64.b64encode(json_params.encode()).decode()
            params['params'] = encoded_params

        if 'nonce' in query_params and isinstance(query_params['nonce'], str):
            params['nonce'] = query_params['nonce']

        if 'data' in query_params and isinstance(query_params['data'], str):
            params['data'] = query_params['data']
        elif 'data' in query_params and isinstance(query_params['data'], (dict, list)):
            params['data'] = json.dumps(query_params['data'])

        if 'timezone' in query_params and isinstance(query_params['timezone'], str):
            params['timezone'] = query_params['timezone']

        if 'lang' in query_params and isinstance(query_params['lang'], str):
            params['lang'] = query_params['lang']

        if 'type' in query_params and isinstance(query_params['type'], str):
            params['type'] = query_params['type']

        if 'includeAttachments' in query_params and isinstance(query_params['includeAttachments'], bool):
            params['includeAttachments'] = query_params['includeAttachments']

        if 'format' in query_params and isinstance(query_params['format'], str):
            params['format'] = query_params['format']

        if 'accessible' in query_params and isinstance(query_params['accessible'], bool):
            params['accessible'] = query_params['accessible']

        if 'excludePages' in query_params and isinstance(query_params['excludePages'], list):
            params['excludePages'] = query_params['excludePages']

        if 'theme' in query_params and isinstance(query_params['theme'], str):
            params['theme'] = query_params['theme']

        if 'template' in query_params and isinstance(query_params['template'], str):
            params['template'] = query_params['template']

        return f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    
