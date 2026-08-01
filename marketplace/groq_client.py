import os
from typing import List

try:
    from groq import Groq
except Exception:
    Groq = None

# Only import Django settings if a settings module is configured
try:
    if os.environ.get('DJANGO_SETTINGS_MODULE'):
        from django.conf import settings
    else:
        settings = None
except Exception:
    settings = None


class GroqClient:
    def __init__(self, api_key: str | None = None):
        # Preference order: explicit api_key -> environment -> Django settings
        env_key = os.environ.get('GROQ_API_KEY')
        django_key = None
        # Only try to read Django settings if DJANGO_SETTINGS_MODULE is configured
        if settings and os.environ.get('DJANGO_SETTINGS_MODULE'):
            try:
                django_key = getattr(settings, 'GROQ_API_KEY', None)
            except Exception:
                django_key = None
        self.api_key = api_key or env_key or django_key
        if Groq and self.api_key:
            self.client = Groq(api_key=self.api_key)
        else:
            self.client = None

    def chat(self, messages: List[dict], model: str = 'llama-3.3-70b-versatile') -> str:
        """Perform a chat completion using the Groq SDK.

        messages: list of {"role": "user|system|assistant", "content": "..."}
        Returns the assistant message text or raises RuntimeError.
        """
        if not self.client:
            raise RuntimeError('Groq SDK is not available or GROQ_API_KEY not configured')
        resp = self.client.chat.completions.create(
            messages=messages,
            model=model,
        )
        try:
            content = resp.choices[0].message.content
            return str(content) if content is not None else ''
        except Exception as e:
            raise RuntimeError('Invalid response from Groq API') from e
