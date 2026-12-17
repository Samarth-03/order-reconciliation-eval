"""Build the model-visible prompts and turn replies into patches."""

from difflib import unified_diff
from io import StringIO
import json
import re

from patch_benchmark.execution import MAX_PATCH_BYTES
from patch_benchmark.study import FEEDBACK, INITIAL


SUBMISSION_FORMATS = ("diff", "source")
PATCH_FENCE = re.compile(r"```(?:diff|patch)?\s*\n(.*?)\n```", re.DOTALL)
SOURCE_FENCE = re.compile(r"```(?:python|py)?[^\S\n]*\n(.*?)\n```", re.DOTALL)


def initial_prompt(files, submission_format="diff"):
    sections = "\n\n".join(f"<file name=\"{name}\">\n{content}</file>" for name, content in files.items())
    if submission_format == "source":
        return (
            "Repair this Python payment ledger. Use only the files in this message. "
            "Do not call tools or access other files. For this run, return only the complete "
            "replacement Python source for starter.py. The runner creates the diff from your "
            "source, which fulfills the submission instruction in TASK.md.\n\n" + sections
        )
    return (
        "Repair this Python payment ledger. Use only the files in this message. "
        "Do not call tools or access other files. Return only a unified diff against the "
        "original starter.py, with paths a/starter.py and b/starter.py.\n\n" + sections
    )


def revision_instructions(submission_format):
    if submission_format == "source":
        return (
            "Return the complete replacement Python source for starter.py. Include every "
            "function and import needed by the file. If the first source is correct, return it again."
        )
    return (
        "Return one complete final diff against the original starter.py. If the first diff "
        "is already correct, return it again."
    )


def revision_prompt(prompt, reply, feedback, submission_format="diff"):
    return (
        f"{prompt}\n\nYour first response follows. Public test feedback follows it. "
        f"{revision_instructions(submission_format)}\n\n"
        f"<first_response>\n{reply}\n</first_response>\n\n"
        f"<public_feedback>\n{json.dumps(feedback, indent=2)}\n</public_feedback>"
    )


def prompt_for_arm(prompt, reply, feedback, submission_format, arm, *, controlled):
    if arm == INITIAL:
        return prompt
    if not controlled:
        return revision_prompt(prompt, reply, feedback, submission_format)
    visible_feedback = json.dumps(feedback, indent=2) if arm == FEEDBACK else "Public test feedback is withheld for this revision."
    return (
        f"{prompt}\n\nReview your first response and the public feedback section. "
        f"{revision_instructions(submission_format)}\n\n"
        f"<first_response>\n{reply}\n</first_response>\n\n"
        f"<public_feedback>\n{visible_feedback}\n</public_feedback>"
    )


def extract_patch(reply):
    if not reply.strip():
        return ""
    text = reply.strip("\r\n")
    match = PATCH_FENCE.fullmatch(text.strip())
    if match:
        text = match.group(1)
    return text + "\n"


def diff_from_source(reply, starter):
    source = reply.replace("\r\n", "\n").replace("\r", "\n")
    match = SOURCE_FENCE.fullmatch(source.strip())
    if match:
        source = match.group(1) + "\n"
    if not source.strip() or len(source.encode("utf-8")) > MAX_PATCH_BYTES:
        return ""
    if not source.endswith("\n"):
        source += "\n"
    return "".join(unified_diff(
        list(StringIO(starter)), list(StringIO(source)), fromfile="a/starter.py", tofile="b/starter.py",
    ))
