# Copyright (c) 2023, Zoran Krleza (zoran.krleza@true-north.hr)
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

import json
from types import SimpleNamespace

import gitlab
import pytest
from ansible_collections.community.internal_test_tools.tests.unit.plugins.modules.utils import set_module_args

from ansible_collections.community.general.plugins.modules import gitlab_group_access_token
from ansible_collections.community.general.plugins.modules.gitlab_group_access_token import GitLabGroupAccessToken

# python-gitlab 3.1+ is needed for python-gitlab access tokens api
PYTHON_GITLAB_MINIMAL_VERSION = (3, 1)


def python_gitlab_version_match_requirement():
    return tuple(map(int, gitlab.__version__.split("."))) >= PYTHON_GITLAB_MINIMAL_VERSION


def _dummy(x):
    """Dummy function.  Only used as a placeholder for toplevel definitions when the test is going
    to be skipped anyway"""
    return x


pytestmark = []
try:
    from .gitlab import (
        GitlabModuleTestCase,
        resp_create_group_access_tokens,
        resp_get_group,
        resp_get_user,
        resp_list_group_access_tokens,
        resp_revoke_group_access_tokens,
    )

except ImportError:
    pytestmark.append(pytest.mark.skip("Could not load gitlab module required for testing"))
    # Need to set these to something so that we don't fail when parsing
    GitlabModuleTestCase = object  # type: ignore
    resp_list_group_access_tokens = _dummy
    resp_create_group_access_tokens = _dummy
    resp_revoke_group_access_tokens = _dummy
    resp_get_user = _dummy
    resp_get_group = _dummy

# Unit tests requirements
try:
    from httmock import with_httmock  # noqa
except ImportError:
    pytestmark.append(pytest.mark.skip("Could not load httmock module required for testing"))
    with_httmock = _dummy


class TestGitlabGroupAccessToken(GitlabModuleTestCase):
    @with_httmock(resp_get_user)
    def setUp(self):
        super().setUp()
        if not python_gitlab_version_match_requirement():
            self.skipTest(
                f"python-gitlab {'.'.join(map(str, PYTHON_GITLAB_MINIMAL_VERSION))}+ is needed for gitlab_group_access_token"
            )

        self.moduleUtil = GitLabGroupAccessToken(module=self.mock_module, gitlab_instance=self.gitlab_instance)

    @with_httmock(resp_get_group)
    @with_httmock(resp_list_group_access_tokens)
    def test_find_access_token(self):
        group = self.gitlab_instance.groups.get(1)
        self.assertIsNotNone(group)

        rvalue = self.moduleUtil.find_access_token(group, "test-token")
        self.assertEqual(rvalue, False)
        self.assertIsNotNone(self.moduleUtil.access_token_object)
        self.assertEqual(self.moduleUtil.access_token_object.id, 691)
        self.assertFalse(self.moduleUtil.access_token_object.revoked)

    @with_httmock(resp_get_group)
    @with_httmock(resp_list_group_access_tokens)
    def test_find_access_token_old_format(self):
        group = self.gitlab_instance.groups.get(1)
        self.assertIsNotNone(group)

        rvalue = self.moduleUtil.find_access_token(group, "test-token-no-revoked")
        self.assertEqual(rvalue, False)
        self.assertIsNotNone(self.moduleUtil.access_token_object)
        self.assertEqual(self.moduleUtil.access_token_object.id, 695)
        self.assertFalse(hasattr(self.moduleUtil.access_token_object, "revoked"))

    @with_httmock(resp_get_group)
    @with_httmock(resp_list_group_access_tokens)
    def test_find_revoked_access_token(self):
        group = self.gitlab_instance.groups.get(1)
        self.assertIsNotNone(group)

        rvalue = self.moduleUtil.find_access_token(group, "test-token-three")
        self.assertEqual(rvalue, False)
        self.assertIsNone(self.moduleUtil.access_token_object)

    @with_httmock(resp_get_group)
    @with_httmock(resp_list_group_access_tokens)
    def test_find_access_token_negative(self):
        groups = self.gitlab_instance.groups.get(1)
        self.assertIsNotNone(groups)

        rvalue = self.moduleUtil.find_access_token(groups, "nonexisting")
        self.assertEqual(rvalue, False)
        self.assertIsNone(self.moduleUtil.access_token_object)

    @with_httmock(resp_get_group)
    @with_httmock(resp_create_group_access_tokens)
    def test_create_access_token(self):
        groups = self.gitlab_instance.groups.get(1)
        self.assertIsNotNone(groups)

        rvalue = self.moduleUtil.create_access_token(
            groups, {"name": "tokenXYZ", "scopes": ["api"], "access_level": 20, "expires_at": "2024-12-31"}
        )
        self.assertEqual(rvalue, True)
        self.assertIsNotNone(self.moduleUtil.access_token_object)

    @with_httmock(resp_get_group)
    @with_httmock(resp_list_group_access_tokens)
    @with_httmock(resp_revoke_group_access_tokens)
    def test_revoke_access_token(self):
        groups = self.gitlab_instance.groups.get(1)
        self.assertIsNotNone(groups)

        rvalue = self.moduleUtil.find_access_token(groups, "test-token")
        self.assertEqual(rvalue, False)
        self.assertIsNotNone(self.moduleUtil.access_token_object)

        rvalue = self.moduleUtil.revoke_access_token()
        self.assertEqual(rvalue, True)


@pytest.fixture
def module_args():
    return {
        "api_url": "https://gitlab.example.invalid",
        "api_token": "fake-api-token",
        "group": "test-group/test-subgroup",
        "name": "test-token",
        "scopes": ["api"],
        "access_level": "developer",
        "expires_at": "2027-12-31",
    }


@pytest.fixture
def existing_token(mocker, module_args):
    attrs = {key: module_args[key] for key in ("name", "scopes", "expires_at")}
    attrs.update(id=691, access_level=30, revoked=False)
    return SimpleNamespace(**attrs, _attrs=attrs, delete=mocker.Mock())


@pytest.fixture
def group(mocker, existing_token):
    group = mocker.Mock()
    group.access_tokens.list.return_value = [existing_token]
    group.access_tokens.create.return_value = SimpleNamespace(
        _attrs=dict(existing_token._attrs, id=692, token="new-token-secret")
    )
    instance = mocker.Mock()
    instance.groups.get.return_value = group
    mocker.patch.object(gitlab_group_access_token, "gitlab_authentication", return_value=instance)
    return group


@pytest.fixture
def run_module(capsys, module_args, group):
    def run(**overrides):
        with set_module_args(dict(module_args, **overrides)), pytest.raises(SystemExit):
            gitlab_group_access_token.main()
        return json.loads(capsys.readouterr().out)

    return run


@pytest.mark.parametrize("recreate", ["never", "always", "state_change"])
@pytest.mark.parametrize(
    "changes",
    [{}, {"scopes": ["read_api"]}, {"access_level": "reporter"}, {"expires_at": "2027-06-30"}],
    ids=["matching", "different-scopes", "different-access-level", "different-expiration"],
)
def test_existing_access_token(run_module, group, existing_token, mocker, recreate, changes, module_args):
    compare = mocker.spy(GitLabGroupAccessToken, "access_tokens_equal")

    result = run_module(recreate=recreate, **changes)

    if recreate == "state_change":
        compare.assert_called_once()
    else:
        compare.assert_not_called()
    changed = recreate == "always" or (recreate == "state_change" and bool(changes))
    if changed:
        assert result["changed"]
        assert result["msg"] == "Successfully created access token"
        assert result["access_token"] == group.access_tokens.create.return_value._attrs
    else:
        assert not result["changed"]
        assert result["msg"] == "Access token already exists"
        assert result["access_token"] == existing_token._attrs

    if changed:
        existing_token.delete.assert_called_once_with()
        expected_args = {key: module_args[key] for key in ("name", "scopes", "expires_at")}
        expected_args.update(changes)
        expected_args["access_level"] = 20 if "access_level" in changes else 30
        group.access_tokens.create.assert_called_once_with(expected_args)
    else:
        existing_token.delete.assert_not_called()
        group.access_tokens.create.assert_not_called()


@pytest.mark.parametrize("recreate", ["never", "always", "state_change"])
@pytest.mark.parametrize("token_state", ["missing", "matching", "different"])
def test_present_check_mode(run_module, group, existing_token, mocker, recreate, token_state):
    if token_state == "missing":
        group.access_tokens.list.return_value = []
    elif token_state == "different":
        existing_token.scopes = ["read_api"]
    compare = mocker.spy(GitLabGroupAccessToken, "access_tokens_equal")
    create = mocker.spy(GitLabGroupAccessToken, "create_access_token")
    revoke = mocker.spy(GitLabGroupAccessToken, "revoke_access_token")

    result = run_module(recreate=recreate, _ansible_check_mode=True)

    assert result["changed"]
    assert result["msg"] == "Successfully created access token"
    assert result["access_token"] == {}
    compare.assert_not_called()
    create.assert_not_called()
    revoke.assert_not_called()
    existing_token.delete.assert_not_called()
    group.access_tokens.create.assert_not_called()


@pytest.mark.parametrize("recreate", ["never", "always", "state_change"])
@pytest.mark.parametrize("check_mode", [False, True])
def test_create_missing_access_token(run_module, group, existing_token, mocker, module_args, recreate, check_mode):
    group.access_tokens.list.return_value = []
    compare = mocker.spy(GitLabGroupAccessToken, "access_tokens_equal")

    result = run_module(recreate=recreate, _ansible_check_mode=check_mode)

    assert result["changed"]
    assert result["msg"] == "Successfully created access token"
    compare.assert_not_called()
    existing_token.delete.assert_not_called()
    if check_mode:
        assert result["access_token"] == {}
        group.access_tokens.create.assert_not_called()
    else:
        assert result["access_token"] == group.access_tokens.create.return_value._attrs
        expected_args = {key: module_args[key] for key in ("name", "scopes", "expires_at")}
        group.access_tokens.create.assert_called_once_with(dict(expected_args, access_level=30))


@pytest.mark.parametrize("check_mode", [False, True])
@pytest.mark.parametrize("exists", [False, True])
def test_absent_access_token(run_module, group, existing_token, check_mode, exists):
    if not exists:
        group.access_tokens.list.return_value = []

    result = run_module(state="absent", _ansible_check_mode=check_mode)

    assert result["changed"] == exists
    assert result["msg"] == (
        "Successfully deleted access token test-token" if exists else "Access token does not exists"
    )
    group.access_tokens.create.assert_not_called()
    if exists and not check_mode:
        existing_token.delete.assert_called_once_with()
    else:
        existing_token.delete.assert_not_called()


def test_create_access_token_failure(run_module, group, existing_token):
    group.access_tokens.list.return_value = []
    group.access_tokens.create.side_effect = gitlab.exceptions.GitlabCreateError("creation failed", 400)

    result = run_module()

    assert result["failed"]
    assert "Failed to create access token: 400: creation failed" in result["msg"]
    existing_token.delete.assert_not_called()


def test_group_not_found(run_module, group):
    group_client = gitlab_group_access_token.gitlab_authentication.return_value
    group_client.groups.get.side_effect = gitlab.exceptions.GitlabGetError("group not found", 404)

    result = run_module()

    assert result["failed"]
    assert "group test-group/test-subgroup does not exists" in result["msg"]
    group.access_tokens.list.assert_not_called()
    group.access_tokens.create.assert_not_called()
