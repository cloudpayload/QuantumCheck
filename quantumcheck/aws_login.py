"""Avoid custom commands and assumed roles during automatic profile discovery."""
import os
from functools import partial
import re
import shlex
import shutil
import subprocess
from pathlib import Path


class LoginSetupError(Exception):
    """Fixed public error string. No raw SDK or CLI responses."""


_SIMPLE_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.@+-]*")
_MANUAL_ONLY = {"credential_process", "role_arn", "web_identity_token_file",
                "source_profile", "credential_source", "mfa_serial", "external_id"}
_ENV_LOGIN = ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
              "AWS_SECURITY_TOKEN", "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_ROLE_ARN",
              "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI", "AWS_CONTAINER_CREDENTIALS_FULL_URI")
_MAX_PROFILES = 8


def _kind(config):
    """Recognize only a single, direct provider. Never follow role chains for discovery."""
    if _MANUAL_ONLY.intersection(config):
        return None
    browser = bool(config.get("login_session"))
    sso = bool(config.get("sso_session") or config.get("sso_start_url"))
    keys = bool(config.get("aws_access_key_id") or config.get("aws_secret_access_key"))
    if sum((browser, sso, keys)) != 1:
        return None
    if browser:
        return "browser"
    if sso and config.get("sso_account_id") and config.get("sso_role_name"):
        return "sso"
    if keys and config.get("aws_access_key_id") and config.get("aws_secret_access_key"):
        return "keys"
    return None


def profile_plan(explicit):
    """Map a profile to its allowed provider. None keeps the selected SDK chain."""
    if explicit is not None:
        return {explicit: None}
    if any(os.environ.get(key) for key in _ENV_LOGIN):
        return {None: None}
    # Honor a shell's selection even if it is missing or expired.
    selected = os.environ.get("AWS_DEFAULT_PROFILE") or os.environ.get("AWS_PROFILE")
    if selected:
        return {selected: None}
    try:
        from botocore.session import Session
        profiles = Session().full_config.get("profiles", {})
    except ImportError:
        return {None: None}  # LiveSession supplies the SDK installation instructions.
    except Exception:
        raise LoginSetupError("Cannot read AWS profiles. Check aws configure list-profiles.") from None
    candidates = {}
    for name, config in profiles.items():
        kind = _kind(config)
        if kind and _SIMPLE_NAME.fullmatch(name):
            candidates[name] = kind
        elif name == "default" and (_MANUAL_ONLY.intersection(config) or any(
                key in config for key in ("login_session", "sso_session", "sso_start_url",
                                          "aws_access_key_id", "aws_secret_access_key"))):
            raise LoginSetupError("The default profile requires an explicit choice. "
                                  "Use --profile default or --profile NAME.")
    if len(candidates) > _MAX_PROFILES:
        raise LoginSetupError("Several AWS profiles are configured. Choose one with --profile NAME. "
                              "To list them, run aws configure list-profiles.")
    if candidates:
        return candidates
    if any(_MANUAL_ONLY.intersection(c) or _kind(c) for c in profiles.values()):
        raise LoginSetupError("These profiles need an explicit choice. Use --profile NAME. "
                              "To list them, run aws configure list-profiles.")
    return {None: None}  # Retain the normal SDK chain for e.g. an instance role.


class _LoginCommand(subprocess.Popen):
    def communicate(self, *args, **kwargs):
        try:
            return super().communicate(*args, timeout=25, **kwargs)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            self.kill()
            super().communicate()
            raise


def _noninteractive_cli(argv, *, region, **kwargs):
    """Only the fixed AWS CLI command below may be run for direct login profiles."""
    # Browser sessions may have to refresh before the first STS call. Set both
    # supported variables for the child only, including on later refreshes.
    env = dict(os.environ, AWS_REGION=region, AWS_DEFAULT_REGION=region, AWS_PAGER="",
               AWS_EC2_METADATA_DISABLED="true", AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true")
    return _LoginCommand(argv, stdin=subprocess.DEVNULL, env=env, **kwargs)


def session_for_profile(profile, *, automatic=None, region=None):
    """Bind a detected profile to its approved source, with no ambient fallback."""
    import boto3
    from botocore.session import Session
    from botocore.credentials import CredentialResolver, ProcessProvider, RefreshableCredentials
    from botocore.exceptions import CredentialRetrievalError, NoCredentialsError, NoRegionError

    core = Session(profile=profile)
    core.set_config_variable("ignore_configured_endpoint_urls", True)
    region = region or os.environ.get("AWS_REGION")
    if region:
        core.set_config_variable("region", region)
    if not profile:
        return boto3.Session(botocore_session=core), False
    config = core.get_scoped_config()
    if automatic is not None and _kind(config) != automatic:
        raise LoginSetupError("AWS profile settings changed. Please rerun the command.")
    if not config.get("login_session"):
        if not automatic:
            # A named selection must never silently inherit a container or
            # instance identity unrelated to the profile the user picked.
            chain = core.get_component("credential_provider")
            providers = [p for p in chain.providers if p.METHOD not in
                         ("iam-role", "container-role", "ec2-credentials-file", "boto-config", "env")]
            core.register_component("credential_provider", CredentialResolver(providers))
        else:
            allowed = {"sso": ("sso",), "keys": ("shared-credentials-file", "config-file")}
            chain = core.get_component("credential_provider")
            providers = [chain.get_provider(method) for method in allowed[automatic]]
            core.register_component("credential_provider", CredentialResolver(providers))
        return boto3.Session(botocore_session=core), False
    aws = shutil.which("aws")
    if not aws or not Path(aws).is_absolute():
        raise LoginSetupError("This browser profile needs AWS CLI v2.32 or newer on your PATH.")
    if not _SIMPLE_NAME.fullmatch(profile):
        raise LoginSetupError("Choose a browser profile with a simple name, such as quantumcheck-console.")
    if any(c in aws for c in ('"', '\n', '\r')) or (os.name != "nt" and '\\' in aws):
        raise LoginSetupError("Use the standard AWS CLI installation path.")
    # This selects a sign-in endpoint only. Regional inventory is handled by _scope.
    login_region = region or os.environ.get("AWS_REGION") or core.get_config_variable("region") or "us-east-1"
    core.set_config_variable("region", login_region)
    argv = [aws, "configure", "export-credentials", "--profile", profile, "--format", "process",
            "--no-cli-auto-prompt"]
    command = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)

    class LoginProcess(ProcessProvider):
        def _retrieve_credentials_using(self, command):
            try:
                return super()._retrieve_credentials_using(command)
            except CredentialRetrievalError as exc:
                # Only definite login failures are safe to skip. Never surface CLI stderr.
                message = str(exc.kwargs.get("error_msg", "")).lower()
                if "(noregion)" in message or "must specify a region" in message:
                    raise NoRegionError() from None
                if any(term in message for term in ("your session has expired", "loginrefreshrequired",
                                                    "login session token does not exist")):
                    raise NoCredentialsError() from None
                raise CredentialRetrievalError(provider=self.METHOD, error_msg="Login unavailable") from None

        def load(self):
            creds = super().load()
            # AWS login sessions can have 15-minute tokens. The standard process
            # provider would start the CLI again for every signed request. Only
            # adjust the early refresh windows, never the session's expiration.
            if isinstance(creds, RefreshableCredentials):
                creds._advisory_refresh_timeout = 300
                creds._mandatory_refresh_timeout = 120
            return creds

    provider = LoginProcess(profile, lambda: {
        "profiles": {profile: {"credential_process": command}}
    }, popen=partial(_noninteractive_cli, region=login_region))
    # Never silently use credentials from another profile when the CLI cannot sign in.
    core.register_component("credential_provider", CredentialResolver([provider]))
    return boto3.Session(botocore_session=core), True
