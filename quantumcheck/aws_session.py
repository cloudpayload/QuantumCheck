"""Community Edition. Verify a single AWS account before reading resource data."""
from dataclasses import dataclass, field
from threading import Lock
import re
import sys

from . import __version__
from .aws_common import Issue, PageError, request, safe_reason
from .aws_login import LoginSetupError, profile_plan, session_for_profile

REGION = re.compile(r"[a-z]{2}-[a-z]+(?:-[a-z]+)*-[1-9][0-9]?")
ACCOUNT = re.compile(r"[0-9]{12}")


class SetupError(Exception):
    """Safe user-facing explanation for a failure before evidence collection."""


class InactiveLogin(SetupError):
    """A missing or expired session can be set aside during discovery."""


class DifferentAccount(SetupError):
    """A valid identity outside the requested account."""


@dataclass(frozen=True)
class VerifiedLogin:
    """Bind the caller check to the exact session used for inventory in this run."""
    session: object = field(repr=False)
    account: str = field(repr=False)
    home: str
    manual: list


def valid_region(value):
    return (isinstance(value, str) and REGION.fullmatch(value)
            and not value.startswith(("cn-", "us-gov-", "us-iso", "eu-iso", "us-sec-", "eusc-")))


class LiveSession:
    """Reuse read-only clients. Serialize boto3 session access while creating clients."""

    def __init__(self, profile, *, automatic=None, region=None):
        try:
            from botocore.config import Config
            from botocore.exceptions import ProfileNotFound
            self._session, self.browser_profile = session_for_profile(
                profile, automatic=automatic, region=region)
        except ImportError:
            raise SetupError("AWS support is missing. Use the packaged app or install "
                             "the AWS extra with python3 -m pip install '.[aws]'.") from None
        except LoginSetupError as exc:
            raise SetupError(str(exc)) from None
        except ProfileNotFound:
            raise SetupError("The requested profile was not found. Check aws configure list-profiles.") from None
        except Exception:
            raise SetupError("Could not load the AWS profile. Check your AWS configuration.") from None
        try:
            self.region_name = region or self._session.region_name or "us-east-1"
            self._config = Config(
                connect_timeout=4, read_timeout=10,
                retries={"mode": "standard", "total_max_attempts": 2},
                ignore_configured_endpoint_urls=True,
                user_agent_extra=f"QuantumCheck/{__version__}")
            self.sign_in_hint = "Sign in with your usual AWS profile and retry."
            hint_name = "NAME"
            if (re.fullmatch(r"[A-Za-z][A-Za-z0-9_.+-]{0,63}", profile or "")
                    and not re.search(r"[0-9]{12}", profile)):
                hint_name = profile
            if self.browser_profile:
                self.sign_in_hint = f"Refresh this browser session with aws login --profile {hint_name}."
            elif automatic == "sso":
                self.sign_in_hint = f"Sign in with aws sso login --profile {hint_name}."
            elif not profile:
                self.sign_in_hint = ("Sign in with your usual AWS profile and retry. For a browser "
                                     "login, run aws login --profile quantumcheck-console.")
            self._clients = {}
            self._lock = Lock()
        except Exception:
            raise SetupError("Could not load the AWS profile. Check the profile name and sign in again.") from None

    def client(self, service, *, region_name):
        services = {"sts", "s3", "ec2", "lambda", "iam", "cloudtrail"}
        if service not in services or not valid_region(region_name):
            raise PageError("outside supported AWS scope")
        key = (service, region_name)
        with self._lock:
            try:
                if key not in self._clients:
                    self._clients[key] = self._session.client(service, region_name=region_name,
                                                              config=self._config)
                return self._clients[key]
            except Exception as exc:
                raise PageError(safe_reason(exc)) from None


def verify_identity(session, requested, expected):
    manual = list(dict.fromkeys(requested or []))
    home = manual[0] if manual else session.region_name
    if not valid_region(home) or not all(valid_region(r) for r in manual):
        raise SetupError("Choose a standard commercial AWS region, for example --region us-east-1.")
    if expected is not None and not ACCOUNT.fullmatch(expected):
        raise SetupError("Supply the 12-digit AWS account number for --expect-account.")
    try:
        identity = request(session.client("sts", region_name=home), "get_caller_identity")
    except PageError as exc:
        hint = getattr(session, "sign_in_hint", "Sign in with your usual AWS profile and retry.")
        if exc.reason == "AWS region missing":
            hint = ("Specify a sign-in region for this run. On macOS or Linux, prefix the command "
                    "with AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1.")
        elif exc.reason == "could not connect to AWS":
            hint = "Check your network and AWS region."
        elif exc.reason == "AWS could not validate the request signature or time":
            hint = "Check your device clock and AWS sign-in."
        error = InactiveLogin if exc.reason == "AWS sign-in missing or expired" else SetupError
        raise error(f"Could not verify the AWS account ({exc.reason}). {hint}") from None
    account = identity.get("Account")
    if not isinstance(account, str) or not ACCOUNT.fullmatch(account):
        raise SetupError("AWS did not return a valid account number. Confirm your sign-in and retry.")
    if not re.fullmatch(rf"arn:aws:(?:iam|sts)::{account}:.+", str(identity.get("Arn", ""))):
        raise SetupError("This version covers standard commercial AWS accounts only.")
    if expected is not None and account != expected:
        raise DifferentAccount("The signed-in AWS account differs from --expect-account. Check your profile.")
    return VerifiedLogin(session, account, home, manual)


def _scope(login):
    session, account, home, manual = login.session, login.account, login.home, login.manual
    if manual:
        return account, manual, "selected", []
    try:
        page = request(session.client("ec2", region_name=home), "describe_regions", AllRegions=False)
        rows = page.get("Regions")
        if not isinstance(rows, list) or not rows:
            raise PageError("region list unavailable")
        active = {row["RegionName"] for row in rows if isinstance(row, dict)
                  and valid_region(row.get("RegionName")) and row.get("OptInStatus") != "not-opted-in"}
        if active:
            problem = [] if len(active) == len(rows) else [
                Issue("AWS", "global", "Some regions were outside the supported scope.",
                      "Compare the region list with your AWS account settings.")]
            return account, sorted(active), "enabled", problem
        raise PageError("region list incomplete")
    except PageError as exc:
        return account, [home], "fallback", [
            Issue("AWS", home, f"Could not list enabled regions ({exc.reason}). Only {home} was selected.",
                  "Ask IT to check ec2:DescribeRegions access or rerun with --region for each region.")]


def _label(profile, account):
    # Profile names can themselves contain account numbers.
    return f"{re.sub(r'[0-9]{12}', '************', profile)} (account ending in {account[-4:]})"


def _choose(verified):
    if len(verified) == 1:
        return verified[0]
    if not (sys.stdin and sys.stdin.isatty() and sys.stderr.isatty()):
        raise SetupError("Multiple AWS profiles are signed in. Use --profile NAME to choose one. "
                         "To list profiles, run aws configure list-profiles.")
    print("Which AWS profile should QuantumCheck use?", file=sys.stderr)
    for number, (name, login) in enumerate(verified, 1):
        print(f"  {number}. {_label(name, login.account)}", file=sys.stderr)
    print("Enter a number, or press Return to cancel. ", file=sys.stderr, end="", flush=True)
    answer = sys.stdin.readline().strip()
    if answer not in {str(i) for i in range(1, len(verified) + 1)}:
        raise SetupError("No profile selected. No inventory or logs were read.")
    return verified[int(answer) - 1]


def signed_in(profile, regions, expected):
    try:
        plan = profile_plan(profile)
    except LoginSetupError as exc:
        raise SetupError(str(exc)) from None
    verified = []
    mismatch = None
    for name, kind in plan.items():
        try:
            options = {"automatic": kind} if kind else {}
            if regions:
                options["region"] = regions[0]
            session = LiveSession(name, **options)
            login = verify_identity(session, regions, expected)
        except (InactiveLogin, DifferentAccount) as exc:
            if len(plan) == 1:
                raise
            if isinstance(exc, DifferentAccount):
                mismatch = exc
        except SetupError as exc:
            if len(plan) == 1:
                raise
            raise SetupError(f"{exc} Could not safely choose a profile. "
                             "Retry or use --profile NAME.") from None
        else:
            verified.append((name, login))
    if not verified:
        if mismatch:
            raise mismatch
        raise SetupError("No active AWS sign-in was found. Sign in with aws login --profile NAME "
                         "or aws sso login --profile NAME, then retry.")
    return _choose(verified)[1]
