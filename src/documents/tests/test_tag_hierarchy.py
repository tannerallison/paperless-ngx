from unittest import mock

from django.contrib.auth.models import Group
from rest_framework import status
from rest_framework.test import APITestCase

from documents import bulk_edit
from documents.models import Document
from documents.models import Tag
from documents.models import Workflow
from documents.models import WorkflowAction
from documents.models import WorkflowTrigger
from documents.serialisers import TagSerializer
from documents.signals.handlers import run_workflows
from paperless_testing.dirs import DirectoriesMixin
from paperless_testing.factories import DocumentFactory
from paperless_testing.factories import TagFactory
from paperless_testing.factories import UserFactory
from paperless_testing.permissions import grant_global
from paperless_testing.permissions import grant_object


class TestTagHierarchyPermissions(APITestCase):
    def test_merge_requires_change_permission_for_every_source(self) -> None:
        requester = UserFactory(username="requester")
        grant_global(requester, "change_tag", "delete_tag", "change_document")
        self.client.force_authenticate(user=requester)
        target = TagFactory(owner=requester)
        permitted_source = TagFactory(owner=requester)
        denied_source = TagFactory(owner=UserFactory(username="source-owner"))
        grant_object(requester, denied_source, "delete_tag")
        document = DocumentFactory(owner=requester)
        document.tags.add(permitted_source, denied_source)

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [permitted_source.pk, denied_source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Tag.objects.filter(pk=permitted_source.pk).exists()
        assert Tag.objects.filter(pk=denied_source.pk).exists()
        assert set(document.tags.values_list("pk", flat=True)) == {
            permitted_source.pk,
            denied_source.pk,
        }
        assert not document.tags.filter(pk=target.pk).exists()

    def test_merge_requires_change_permission_for_target(self) -> None:
        requester = UserFactory(username="requester")
        grant_global(requester, "change_tag", "delete_tag", "change_document")
        self.client.force_authenticate(user=requester)
        source = TagFactory(owner=requester)
        target = TagFactory(owner=UserFactory(username="target-owner"))
        grant_object(requester, target, "view_tag")
        document = DocumentFactory(owner=requester)
        document.tags.add(source)

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Tag.objects.filter(pk=source.pk).exists()
        assert Tag.objects.filter(pk=target.pk).exists()
        assert document.tags.filter(pk=source.pk).exists()
        assert not document.tags.filter(pk=target.pk).exists()

    def test_merge_accepts_editable_and_unrestricted_tags(self) -> None:
        for permission in ("owned", "unowned", "direct", "group", "superuser"):
            with self.subTest(permission=permission):
                requester = UserFactory(
                    username=f"requester-{permission}",
                    superuser=permission == "superuser",
                )
                grant_global(requester, "change_tag", "delete_tag")
                self.client.force_authenticate(user=requester)
                if permission == "owned":
                    owner = requester
                elif permission == "unowned":
                    owner = None
                else:
                    owner = UserFactory(username=f"owner-{permission}")
                source = TagFactory(owner=owner)
                target = TagFactory(owner=owner)

                if permission == "direct":
                    grant_object(
                        requester,
                        source,
                        "view_tag",
                        "change_tag",
                        "delete_tag",
                    )
                    grant_object(requester, target, "view_tag", "change_tag")
                elif permission == "group":
                    group = Group.objects.create(name=f"group-{permission}")
                    requester.groups.add(group)
                    grant_object(
                        group,
                        source,
                        "view_tag",
                        "change_tag",
                        "delete_tag",
                    )
                    grant_object(group, target, "view_tag", "change_tag")

                response = self.client.post(
                    f"/api/tags/{target.pk}/merge/",
                    {"sources": [source.pk]},
                    format="json",
                )

                assert response.status_code == status.HTTP_200_OK
                assert not Tag.objects.filter(pk=source.pk).exists()
                assert Tag.objects.filter(pk=target.pk).exists()

    def test_merge_requires_delete_permission_for_sources(self) -> None:
        requester = UserFactory(username="requester")
        grant_global(requester, "change_tag", "delete_tag")
        self.client.force_authenticate(user=requester)
        source = TagFactory(owner=UserFactory(username="source-owner"))
        grant_object(requester, source, "change_tag")
        target = TagFactory()

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Tag.objects.filter(pk=source.pk).exists()
        assert Tag.objects.filter(pk=target.pk).exists()

    def test_merge_requires_permission_for_surviving_children(self) -> None:
        requester = UserFactory(username="requester")
        grant_global(requester, "change_tag", "delete_tag")
        self.client.force_authenticate(user=requester)
        source = TagFactory()
        target = TagFactory()
        child = TagFactory(owner=UserFactory(username="child-owner"), tn_parent=source)

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Tag.objects.filter(pk=source.pk, tn_parent__isnull=True).exists()
        assert Tag.objects.filter(pk=child.pk, tn_parent=source).exists()

    def test_merge_refuses_inaccessible_documents_without_partial_changes(
        self,
    ) -> None:
        requester = UserFactory(username="requester")
        grant_global(requester, "change_tag", "delete_tag", "change_document")
        self.client.force_authenticate(user=requester)
        source = TagFactory()
        target = TagFactory()
        accessible_document = DocumentFactory(owner=requester)
        inaccessible_document = DocumentFactory(owner=UserFactory(username="other"))
        accessible_document.tags.add(source)
        inaccessible_document.tags.add(source)

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Tag.objects.filter(pk=source.pk).exists()
        assert accessible_document.tags.filter(pk=source.pk).exists()
        assert not accessible_document.tags.filter(pk=target.pk).exists()
        assert inaccessible_document.tags.filter(pk=source.pk).exists()

    def test_merge_checks_permissions_for_documents_on_descendant_tags(self) -> None:
        requester = UserFactory(username="requester")
        grant_global(requester, "change_tag", "delete_tag", "change_document")
        self.client.force_authenticate(user=requester)
        source = TagFactory()
        target = TagFactory()
        child = TagFactory(tn_parent=source)
        grandchild = TagFactory(tn_parent=child)
        document = DocumentFactory(owner=UserFactory(username="other"))
        document.tags.add(grandchild)

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Tag.objects.filter(pk=source.pk).exists()
        child.refresh_from_db()
        assert child.tn_parent_id == source.pk
        assert set(document.tags.values_list("pk", flat=True)) == {grandchild.pk}

    def test_delete_checks_descendant_permissions(self) -> None:
        for mode in ("detail", "bulk", "all"):
            for ownership in ("owned", "unowned", "private", "shared", "superuser"):
                with self.subTest(mode=mode, ownership=ownership):
                    requester = UserFactory(superuser=ownership == "superuser")
                    grant_global(requester, "view_tag", "delete_tag")
                    self.client.force_authenticate(user=requester)
                    if ownership == "owned":
                        descendant_owner = requester
                    elif ownership == "unowned":
                        descendant_owner = None
                    else:
                        descendant_owner = UserFactory()
                    parent = TagFactory(owner=requester)
                    child = TagFactory(tn_parent=parent)
                    grandchild = TagFactory(
                        owner=descendant_owner,
                        tn_parent=child,
                    )
                    if ownership == "shared":
                        grant_object(requester, grandchild, "delete_tag")
                    document = DocumentFactory()
                    document.tags.add(grandchild)
                    ids = [parent.pk, child.pk, grandchild.pk]

                    if mode == "detail":
                        response = self.client.delete(f"/api/tags/{parent.pk}/")
                    else:
                        selection = (
                            {"all": True, "filters": {"id__in": str(parent.pk)}}
                            if mode == "all"
                            else {"objects": [parent.pk]}
                        )
                        response = self.client.post(
                            "/api/bulk_edit_objects/",
                            {"object_type": "tags", "operation": "delete", **selection},
                            format="json",
                        )

                    # Detail deletion accepts explicit delete grants; bulk
                    # deletion requires ownership (or an unowned object).
                    allowed = ownership in ("owned", "unowned", "superuser") or (
                        ownership == "shared" and mode == "detail"
                    )
                    expected_status = status.HTTP_403_FORBIDDEN
                    if allowed:
                        expected_status = (
                            status.HTTP_204_NO_CONTENT
                            if mode == "detail"
                            else status.HTTP_200_OK
                        )
                    assert response.status_code == expected_status
                    assert Tag.objects.filter(pk__in=ids).count() == (
                        0 if allowed else 3
                    )
                    assert document.tags.filter(pk=grandchild.pk).exists() == (
                        not allowed
                    )

    def test_children_only_include_visible_tags(self) -> None:
        owner = UserFactory(username="owner")
        requester = UserFactory(username="requester")
        grant_global(requester, "view_tag")
        parent = Tag.objects.create(name="Visible parent", owner=requester)
        hidden_child = Tag.objects.create(
            name="Hidden child",
            owner=owner,
            tn_parent=parent,
        )
        self.client.force_authenticate(user=requester)

        response = self.client.get("/api/tags/")

        assert response.status_code == 200
        parent_result = next(
            tag for tag in response.data["results"] if tag["id"] == parent.pk
        )
        assert parent_result["children"] == []
        assert hidden_child.pk not in response.data.get("all", [])

        response = self.client.get(f"/api/tags/{parent.pk}/")

        assert response.status_code == 200
        assert response.data["children"] == []


class TestTagHierarchy(DirectoriesMixin, APITestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user = UserFactory(username="admin", superuser=True)
        self.client.force_authenticate(user=self.user)

        self.parent = Tag.objects.create(name="Parent")
        self.child = Tag.objects.create(name="Child", tn_parent=self.parent)

        self.async_task = self.enterContext(
            mock.patch("documents.bulk_edit.bulk_update_documents.apply_async"),
        )

        self.document = Document.objects.create(
            title="doc",
            content="",
            checksum="1",
            mime_type="application/pdf",
        )

    def test_document_api_add_child_adds_parent(self) -> None:
        self.client.patch(
            f"/api/documents/{self.document.pk}/",
            {"tags": [self.child.pk]},
            format="json",
        )
        self.document.refresh_from_db()
        tags = set(self.document.tags.values_list("pk", flat=True))
        assert tags == {self.parent.pk, self.child.pk}

    def test_document_api_add_child_keeps_parent_already_assigned(self) -> None:
        # https://github.com/paperless-ngx/paperless-ngx/issues/13970
        inbox = Tag.objects.create(name="Inbox", is_inbox_tag=True)
        self.document.add_nested_tags([inbox, self.parent])
        self.client.patch(
            f"/api/documents/{self.document.pk}/",
            {"tags": [self.child.pk]},
            format="json",
        )
        self.document.refresh_from_db()
        tags = set(self.document.tags.values_list("pk", flat=True))
        assert tags == {self.parent.pk, self.child.pk}

    def test_document_api_remove_parent_removes_children(self) -> None:
        self.document.add_nested_tags([self.parent, self.child])
        self.client.patch(
            f"/api/documents/{self.document.pk}/",
            {"tags": [self.child.pk]},
            format="json",
        )
        self.document.refresh_from_db()
        assert self.document.tags.count() == 0

    def test_document_api_remove_parent_removes_child(self) -> None:
        self.document.add_nested_tags([self.child])
        self.client.patch(
            f"/api/documents/{self.document.pk}/",
            {"tags": []},
            format="json",
        )
        self.document.refresh_from_db()
        assert self.document.tags.count() == 0

    def test_remove_inbox_tags_removes_nested_children(self) -> None:
        inbox = Tag.objects.create(name="Inbox", is_inbox_tag=True)
        nested = Tag.objects.create(name="Nested", tn_parent=inbox)
        self.document.add_nested_tags([nested])

        resp = self.client.patch(
            f"/api/documents/{self.document.pk}/",
            {"title": "new title", "remove_inbox_tags": True},
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        self.document.refresh_from_db()
        assert self.document.tags.count() == 0

        # A subsequent save must not re-add the inbox tag as an ancestor
        resp = self.client.patch(
            f"/api/documents/{self.document.pk}/",
            {"title": "another title", "tags": [], "remove_inbox_tags": True},
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        self.document.refresh_from_db()
        assert self.document.tags.count() == 0

    def test_remove_inbox_tags_keeps_inbox_when_nested_child_added(self) -> None:
        inbox = Tag.objects.create(name="Inbox", is_inbox_tag=True)
        nested = Tag.objects.create(name="Nested", tn_parent=inbox)
        self.document.add_nested_tags([inbox])

        self.client.patch(
            f"/api/documents/{self.document.pk}/",
            {"tags": [nested.pk], "remove_inbox_tags": True},
            format="json",
        )
        self.document.refresh_from_db()
        tags = set(self.document.tags.values_list("pk", flat=True))
        assert tags == {inbox.pk, nested.pk}

    def test_bulk_edit_respects_hierarchy(self) -> None:
        bulk_edit.add_tag([self.document.pk], self.child.pk)
        self.document.refresh_from_db()
        tags = set(self.document.tags.values_list("pk", flat=True))
        assert tags == {self.parent.pk, self.child.pk}

        bulk_edit.remove_tag([self.document.pk], self.parent.pk)
        self.document.refresh_from_db()
        assert self.document.tags.count() == 0

        bulk_edit.modify_tags([self.document.pk], [self.child.pk], [])
        self.document.refresh_from_db()
        tags = set(self.document.tags.values_list("pk", flat=True))
        assert tags == {self.parent.pk, self.child.pk}

        bulk_edit.modify_tags([self.document.pk], [], [self.parent.pk])
        self.document.refresh_from_db()
        assert self.document.tags.count() == 0

    def test_merge_tags_replaces_sources(self) -> None:
        target = Tag.objects.create(name="Target")
        source_one = Tag.objects.create(name="Source one")
        source_two = Tag.objects.create(name="Source two")
        already_tagged = Document.objects.create(
            title="already tagged",
            content="",
            checksum="2",
            mime_type="application/pdf",
        )
        already_tagged.tags.add(target, source_one)
        self.document.tags.add(source_two)

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source_one.pk, source_two.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        assert not Tag.objects.filter(pk__in=[source_one.pk, source_two.pk]).exists()
        assert set(already_tagged.tags.values_list("pk", flat=True)) == {target.pk}
        assert set(self.document.tags.values_list("pk", flat=True)) == {target.pk}

    def test_merge_reparents_surviving_children(self) -> None:
        source_parent = Tag.objects.create(name="Source parent", tn_parent=self.parent)
        source_child = Tag.objects.create(name="Source child", tn_parent=source_parent)
        surviving_child = Tag.objects.create(
            name="Surviving child",
            tn_parent=source_child,
        )
        another_child = Tag.objects.create(
            name="Another surviving child",
            tn_parent=source_parent,
        )
        target = Tag.objects.create(name="Target")
        self.document.add_nested_tags([surviving_child, another_child])

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source_parent.pk, source_child.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        surviving_child.refresh_from_db()
        another_child.refresh_from_db()
        assert surviving_child.tn_parent_id == target.pk
        assert another_child.tn_parent_id == target.pk
        assert not Tag.objects.filter(
            pk__in=[source_parent.pk, source_child.pk],
        ).exists()
        assert set(self.document.tags.values_list("pk", flat=True)) == {
            target.pk,
            surviving_child.pk,
            another_child.pk,
            self.parent.pk,
        }

    def test_merge_reparents_children_and_updates_descendant_documents(self) -> None:
        source = Tag.objects.create(name="Source")
        child = Tag.objects.create(name="Merge child", tn_parent=source)
        grandchild = Tag.objects.create(name="Merge grandchild", tn_parent=child)
        target = Tag.objects.create(name="Target", tn_parent=self.parent)
        self.document.add_nested_tags([grandchild])

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        child.refresh_from_db()
        assert child.tn_parent_id == target.pk
        assert not Tag.objects.filter(pk=source.pk).exists()
        assert set(self.document.tags.values_list("pk", flat=True)) == {
            self.parent.pk,
            target.pk,
            child.pk,
            grandchild.pk,
        }

    def test_merge_rejects_resulting_hierarchy_over_maximum_depth(self) -> None:
        target_parent = Tag.objects.create(name="Target parent")
        target_grandparent = Tag.objects.create(
            name="Target grandparent",
            tn_parent=target_parent,
        )
        target_great_grandparent = Tag.objects.create(
            name="Target great grandparent",
            tn_parent=target_grandparent,
        )
        target = Tag.objects.create(
            name="Target",
            tn_parent=target_great_grandparent,
        )
        source = Tag.objects.create(name="Source")
        child = Tag.objects.create(name="Depth merge child", tn_parent=source)
        grandchild = Tag.objects.create(
            name="Depth merge grandchild",
            tn_parent=child,
        )
        self.document.add_nested_tags([grandchild])

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Tag.objects.filter(pk=source.pk).exists()
        child.refresh_from_db()
        assert child.tn_parent_id == source.pk
        assert set(self.document.tags.values_list("pk", flat=True)) == {
            source.pk,
            child.pk,
            grandchild.pk,
        }

    def test_merge_allows_target_to_be_descendant_of_source(self) -> None:
        source = Tag.objects.create(name="Source", tn_parent=self.parent)
        target = Tag.objects.create(name="Target", tn_parent=source)
        surviving_child = Tag.objects.create(
            name="Surviving descendant-target child",
            tn_parent=source,
        )
        self.document.add_nested_tags([target, surviving_child])

        response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [source.pk]},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        target.refresh_from_db()
        surviving_child.refresh_from_db()
        assert target.tn_parent_id == self.parent.pk
        assert surviving_child.tn_parent_id == target.pk
        assert not Tag.objects.filter(pk=source.pk).exists()
        assert set(self.document.tags.values_list("pk", flat=True)) == {
            self.parent.pk,
            target.pk,
            surviving_child.pk,
        }

    def test_merge_rejects_empty_and_target_source(self) -> None:
        target = Tag.objects.create(name="Target")

        empty_response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": []},
            format="json",
        )
        self_response = self.client.post(
            f"/api/tags/{target.pk}/merge/",
            {"sources": [target.pk]},
            format="json",
        )

        assert empty_response.status_code == status.HTTP_400_BAD_REQUEST
        assert self_response.status_code == status.HTTP_400_BAD_REQUEST
        assert Tag.objects.filter(pk=target.pk).exists()

    def test_workflow_actions(self) -> None:
        workflow = Workflow.objects.create(name="wf", order=0)
        trigger = WorkflowTrigger.objects.create(
            type=WorkflowTrigger.WorkflowTriggerType.DOCUMENT_ADDED,
        )
        assign_action = WorkflowAction.objects.create()
        assign_action.assign_tags.add(self.child)
        workflow.triggers.add(trigger)
        workflow.actions.add(assign_action)

        run_workflows(trigger.type, self.document)
        self.document.refresh_from_db()
        tags = set(self.document.tags.values_list("pk", flat=True))
        assert tags == {self.parent.pk, self.child.pk}

        # removal
        removal_action = WorkflowAction.objects.create(
            type=WorkflowAction.WorkflowActionType.REMOVAL,
        )
        removal_action.remove_tags.add(self.parent)
        workflow.actions.clear()
        workflow.actions.add(removal_action)

        run_workflows(trigger.type, self.document)
        self.document.refresh_from_db()
        assert self.document.tags.count() == 0

    def test_tag_view_parent_update_adds_parent_to_docs(self) -> None:
        orphan = Tag.objects.create(name="Orphan")
        self.document.tags.add(orphan)

        self.client.patch(
            f"/api/tags/{orphan.pk}/",
            {"parent": self.parent.pk},
            format="json",
        )

        self.document.refresh_from_db()
        tags = set(self.document.tags.values_list("pk", flat=True))
        assert tags == {self.parent.pk, orphan.pk}

    def test_child_document_count_included_when_parent_paginated(self) -> None:
        self.document.tags.add(self.child)

        response = self.client.get(
            "/api/tags/",
            {"page_size": 1, "ordering": "-name"},
        )

        assert response.status_code == 200
        assert response.data["results"][0]["id"] == self.parent.pk

        children = response.data["results"][0]["children"]
        assert len(children) == 1

        child_entry = children[0]
        assert child_entry["id"] == self.child.pk
        assert child_entry["document_count"] == 1

    def test_tag_serializer_populates_document_filter_context(self) -> None:
        context = {}

        serializer = TagSerializer(self.parent, context=context)
        assert serializer.data  # triggers serialization
        assert "document_count_filter" in context

    def test_tag_list_can_order_by_document_count_with_children(self) -> None:
        self.document.tags.add(self.child)

        response = self.client.get(
            "/api/tags/",
            {"ordering": "document_count"},
        )

        assert response.status_code == 200

    def test_cannot_set_parent_to_self(self) -> None:
        tag = Tag.objects.create(name="Selfie")
        resp = self.client.patch(
            f"/api/tags/{tag.pk}/",
            {"parent": tag.pk},
            format="json",
        )
        assert resp.status_code == 400
        assert "Cannot set itself as parent" in str(resp.data["parent"])

    def test_cannot_set_parent_to_descendant(self) -> None:
        a = Tag.objects.create(name="A")
        b = Tag.objects.create(name="B", tn_parent=a)
        c = Tag.objects.create(name="C", tn_parent=b)

        # Attempt to set A's parent to C (descendant) should fail
        resp = self.client.patch(
            f"/api/tags/{a.pk}/",
            {"parent": c.pk},
            format="json",
        )
        assert resp.status_code == 400
        assert "Cannot set parent to a descendant" in str(resp.data["parent"])

    def test_max_depth_on_create(self) -> None:
        a = Tag.objects.create(name="A1")
        b = Tag.objects.create(name="B1", tn_parent=a)
        c = Tag.objects.create(name="C1", tn_parent=b)
        d = Tag.objects.create(name="D1", tn_parent=c)

        # Creating E under D yields depth 5: allowed
        resp_ok = self.client.post(
            "/api/tags/",
            {"name": "E1", "parent": d.pk},
            format="json",
        )
        assert resp_ok.status_code in (200, 201)
        e_id = (
            resp_ok.data["id"] if resp_ok.status_code == 201 else resp_ok.data.get("id")
        )
        assert e_id is not None

        # Creating F under E would yield depth 6: rejected
        resp_fail = self.client.post(
            "/api/tags/",
            {"name": "F1", "parent": e_id},
            format="json",
        )
        assert resp_fail.status_code == 400
        assert "parent" in resp_fail.data
        assert "Maximum nesting depth exceeded" in str(resp_fail.data["parent"])

    def test_max_depth_on_move_subtree(self) -> None:
        a = Tag.objects.create(name="A2")
        b = Tag.objects.create(name="B2", tn_parent=a)
        c = Tag.objects.create(name="C2", tn_parent=b)
        d = Tag.objects.create(name="D2", tn_parent=c)

        x = Tag.objects.create(name="X2")
        y = Tag.objects.create(name="Y2", tn_parent=x)
        assert y.tn_parent_id == x.pk

        # Moving X under D would make deepest node Y exceed depth 5 -> reject
        resp_fail = self.client.patch(
            f"/api/tags/{x.pk}/",
            {"parent": d.pk},
            format="json",
        )
        assert resp_fail.status_code == 400
        assert "Maximum nesting depth exceeded" in str(
            resp_fail.data["parent"],
        )

        # Moving X under C (depth 3) should be allowed (deepest becomes 5)
        resp_ok = self.client.patch(
            f"/api/tags/{x.pk}/",
            {"parent": c.pk},
            format="json",
        )
        assert resp_ok.status_code in (200, 202)
        x.refresh_from_db()
        assert x.tn_parent_id == c.id

    def test_is_root_filter_returns_only_root_tags(self) -> None:
        other_root = Tag.objects.create(name="Other parent")

        response = self.client.get(
            "/api/tags/",
            {"is_root": "true"},
        )

        assert response.status_code == 200
        assert response.data["count"] == 2

        returned_ids = {row["id"] for row in response.data["results"]}
        assert self.child.pk not in returned_ids
        assert self.parent.pk in returned_ids
        assert other_root.pk in returned_ids

        parent_entry = next(
            row for row in response.data["results"] if row["id"] == self.parent.pk
        )
        assert any(child["id"] == self.child.pk for child in parent_entry["children"])
