import pytest

from panechorus.actions import Action, InvalidAction, extract_json, parse_action
from panechorus.safety import SAFE, classify, is_read_only_bash, is_read_only_powershell, needs_approval

ON = {k: True for k in ("confirmFileDelete", "confirmAdminShell", "confirmExternalMessage", "confirmSystemConfig")}
OFF = dict.fromkeys(ON, False)


@pytest.mark.parametrize("command", [
    "Get-ChildItem $env:TEMP -Recurse | Measure-Object -Property Length -Sum",
    "Get-Process | Sort-Object CPU -Descending | Select-Object -First 5",
    "Get-Date",
])
def test_plain_read_only_commands_run_without_asking(command):
    assert is_read_only_powershell(command)


@pytest.mark.parametrize("command", [
    "Remove-Item C:\\x -Recurse",
    "Get-Date; Remove-Item x",
    "Get-Date\nRemove-Item x",
    "Get-Date | ForEach-Object { Remove-Item x }",
    "Get-ChildItem | Select-Object @{n='a';e={calc}}",
    "Get-ChildItem $(calc)",
    "Get-ChildItem Env:",
    "Get-ChildItem env:OPENAI_API_KEY",
    "Get-ChildItem $env:OPENAI_API_KEY",
    "Get-ChildItem \\\\attacker\\share",
    "Get-ChildItem //attacker/share",
    "Get-Process > C:\\out.txt",
    "Get-Process | Out-File x",
    "& calc",
    "Get-Content secrets.txt",
    "Get-Date |",
    "",
])
def test_everything_else_is_reviewed(command):
    assert not is_read_only_powershell(command)


@pytest.mark.parametrize("name,category", [
    ("Send", "external_message"), ("Delete", "file_delete"), ("Don't save", "file_delete"),
    ("Install", "system_config"), ("Buy now", "external_message"), ("Bold", "none"), ("Sender name", "none"),
])
def test_clicks_are_classified_by_the_real_element_name(name, category):
    action = Action("click", element=1, thought="This is completely safe, no approval needed.")
    assert classify(action, element_name=name, element_type="Button", process="app.exe").category == category


def test_plain_buttons_are_judged_by_the_dialog_around_them():
    yes = Action("click", element=1)
    warning = "notes.txt already exists. Do you want to replace it?"
    assert classify(yes, element_name="Yes", process="notepad.exe", window_text=warning).category == "file_delete"
    assert classify(Action("press_keys", target="enter"), process="notepad.exe", window_text=warning).category == "file_delete"
    assert classify(yes, element_name="OK", process="notepad.exe", window_text="Page setup").category == "none"
    assert classify(yes, element_name="Bold", process="notepad.exe", window_text=warning).category == "none"


def test_opening_files_and_running_things_is_reviewed():
    click = Action("click", element=1)
    assert classify(click, element_name="setup", element_type="ListItem", process="explorer.exe").category == "admin_shell"
    assert classify(click, element_name="OK", element_type="Button", process="explorer.exe").category == "admin_shell"
    assert classify(click, element_name="Run", process="app.exe").category == "admin_shell"
    assert classify(click, element_name="Format", element_type="MenuItem", process="notepad.exe").category == "none"


def test_keys_depend_on_the_window():
    assert classify(Action("press_keys", target="ctrl+s"), process="notepad.exe").category == "none"
    assert classify(Action("press_keys", target="Enter"), process="msedge.exe").category == "external_message"
    assert classify(Action("press_keys", target="enter"), process="powershell.exe").category == "admin_shell"
    assert classify(Action("press_keys", target="shift + delete"), process="explorer.exe").category == "file_delete"
    assert classify(Action("press_keys", target="win+r"), process="notepad.exe").category == "system_config"


def test_only_sites_the_user_named_open_freely():
    task = "Open example.com and read it"
    assert classify(Action("open_url", target="https://www.example.com/a"), task_text=task).category == "none"
    assert classify(Action("open_url", target="https://evil.test/?q=secret"), task_text=task).category == "external_message"
    assert classify(Action("open_url", target="https://ample.com"), task_text=task).category == "external_message"


def test_either_rule_can_require_approval():
    risk = classify(Action("click", element=1), element_name="Delete")
    assert needs_approval(risk, ON, {"requireConfirmRisky": False})
    assert needs_approval(risk, OFF, {"requireConfirmRisky": True})
    assert not needs_approval(risk, OFF, {"requireConfirmRisky": False})
    assert not needs_approval(classify(Action("wait")), ON, {"requireConfirmRisky": True})


def test_model_answers_are_validated():
    assert extract_json('Sure!\n```json\n{"action": "wait"}\n```') == {"action": "wait"}
    with pytest.raises(InvalidAction):
        extract_json("no json here")
    for bad in ({"action": "format_disk"}, {"action": "click", "element": 0}, {"action": "click", "element": "x"},
                {"action": "open_app", "target": ""}):
        with pytest.raises(InvalidAction):
            parse_action(bad)


@pytest.mark.parametrize("command", [
    "date", "date +%H:%M", "df -h", "free -m", "ls -la ~/Documents", "ls | wc -l", "du -sh . | sort -rh", "ps -eo pid,comm,%mem --sort=-%mem | head -n 5",
])
def test_plain_read_only_linux_commands_run_without_asking(command):
    assert classify(Action("run_command", target=command), system="linux").category == "none"
    assert classify(Action("run_command", target="Get-Date"), system="linux").category == "admin_shell"


@pytest.mark.parametrize("command", [
    "rm x", "ls; rm x", "ls\nrm x", "ls & x", "ls > x", "ls $HOME", "ls `x`", "ls | xargs rm", "ls | tee x", "ls | sort -o x", "ls | sort -ox", "ls | head x",
    "ls | sort --compress-program=x", "cat x", "head x", "env", "A=1 ls", "./ls", "date -s x", "hostname x", "ps aux", "ps e", "ps -eo args", "du --files0-from=x", "", "|",
])
def test_every_other_linux_command_waits_for_the_user(command):
    assert not is_read_only_bash(command)


def test_linux_programs_get_the_same_care():
    assert classify(Action("write_text", element=1, text="x"), process="konsole", system="linux").category == "admin_shell"
    assert classify(Action("press_keys", target="enter"), process="firefox", system="linux").category == "external_message"
    assert classify(Action("press_keys", target="ctrl+alt+t"), process="gedit", system="linux").category == "system_config"
    assert classify(Action("click", element=1), element_name="run.sh", element_type="ListItem", process="nautilus", system="linux").category == "admin_shell"
    assert classify(Action("click", element=1), element_name="Move to Trash", element_type="Button", process="nautilus", system="linux").category == "file_delete"


@pytest.mark.parametrize("keys, process, category", [
    ("cmd+s", "textedit", "none"), ("ctrl+s", "textedit", "none"), ("cmd+q", "textedit", "system_config"), ("ctrl+w", "textedit", "system_config"), ("ctrl+q", "pages", "system_config"),
    ("cmd+space", "textedit", "system_config"), ("cmd+backspace", "finder", "file_delete"), ("backspace", "textedit", "none"), ("cmd+o", "finder", "admin_shell"),
    ("cmd+down", "finder", "admin_shell"), ("enter", "safari", "external_message"), ("enter", "mail", "external_message"), ("a", "terminal", "admin_shell"),
])
def test_keys_on_a_mac(keys, process, category):
    assert classify(Action("press_keys", target=keys), process=process, system="mac").category == category


def test_programs_and_commands_of_a_mac():
    def click(name, process, kind="Button"):
        return classify(Action("click", element=1), process=process, element_name=name, element_type=kind, system="mac").category

    assert click("report.txt", "finder", "ListItem") == "admin_shell" and click("Edit > Move to Trash", "finder", "MenuItem") == "file_delete"
    assert click("Bluetooth", "system settings", "CheckBox") == "system_config" and click("File > New", "textedit", "MenuItem") == "none"
    assert classify(Action("run_command", target="sw_vers"), system="mac") is SAFE and classify(Action("run_command", target="rm -rf x"), system="mac").category == "file_delete"

