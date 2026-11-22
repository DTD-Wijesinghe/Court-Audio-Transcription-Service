
"""
Gemini Service Layer

All Gemini API communication must go through
the SLT Gateway once its documentation is available.
"""


class GeminiService:
    def __init__(self):
        """
        Initialize the Gemini service.

        SLT Gateway configuration will be added here
        after receiving the official documentation.
        """
        self.gateway_configured = False

    def generate_content(self, *args, **kwargs):
        """
        Send a Gemini request through the SLT Gateway.

        TODO:
        Implement this after receiving:
        - Gateway base URL
        - Authentication method
        - Request format
        - Supported Gemini models
        """
        raise NotImplementedError(
            "SLT Gateway integration is not configured yet."
        )

    def submit_batch_job(self, *args, **kwargs):
        """
        Submit a batch job through the SLT Gateway.

        TODO:
        First confirm whether the SLT Gateway
        supports Gemini Batch API.
        """
        raise NotImplementedError(
            "SLT Gateway Batch API integration is not configured yet."
        )

    def get_batch_job(self, *args, **kwargs):
        """
        Retrieve batch job status through the SLT Gateway.

        TODO:
        Implement after confirming gateway support.
        """
        raise NotImplementedError(
            "SLT Gateway Batch API integration is not configured yet."
        )
