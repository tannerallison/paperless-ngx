import { NgClass, NgTemplateOutlet } from '@angular/common'
import { Component, inject } from '@angular/core'
import { FormsModule, ReactiveFormsModule } from '@angular/forms'
import { RouterModule } from '@angular/router'
import { NgbDropdownModule, NgbPaginationModule } from '@ng-bootstrap/ng-bootstrap'
import { takeUntil } from 'rxjs/operators'
import { BootstrapIconComponent } from 'src/app/components/common/bootstrap-icon/bootstrap-icon.component'
import { TagEditDialogComponent } from 'src/app/components/common/edit-dialog/tag-edit-dialog/tag-edit-dialog.component'
import { TagMergeDialogComponent } from 'src/app/components/common/tag-merge-dialog/tag-merge-dialog.component'
import { FILTER_HAS_TAGS_ALL } from 'src/app/data/filter-rule-type'
import { Tag } from 'src/app/data/tag'
import { IfPermissionsDirective } from 'src/app/directives/if-permissions.directive'
import { SortableDirective } from 'src/app/directives/sortable.directive'
import { PermissionType } from 'src/app/services/permissions.service'
import { TagService } from 'src/app/services/rest/tag.service'
import { ManagementListComponent } from '../management-list.component'

@Component({
  selector: 'pngx-tag-list',
  templateUrl: './../management-list.component.html',
  styleUrls: ['./../management-list.component.scss'],
  imports: [
    SortableDirective,
    IfPermissionsDirective,
    FormsModule,
    ReactiveFormsModule,
    RouterModule,
    NgClass,
    NgTemplateOutlet,
    NgbDropdownModule,
    NgbPaginationModule,
    BootstrapIconComponent,
  ],
})
export class TagListComponent extends ManagementListComponent<Tag> {
  private readonly tagService = inject(TagService)

  constructor() {
    super()
    this.service = this.tagService
    this.editDialogComponent = TagEditDialogComponent
    this.filterRuleType = FILTER_HAS_TAGS_ALL
    this.typeName = $localize`tag`
    this.typeNamePlural = $localize`tags`
    this.permissionType = PermissionType.Tag
    this.extraColumns = [
      {
        key: 'color',
        name: $localize`Color`,
        badgeFn: (t: Tag) => ({
          text: t.color,
          textColor: t.text_color,
          backgroundColor: t.color,
        }),
      },
    ]
  }

  getDeleteMessage(object: Tag) {
    return $localize`Do you really want to delete the tag "${object.name}"?`
  }

  override reloadData(extraParams: { [key: string]: any } = null) {
    const params = this.nameFilter?.length
      ? extraParams
      : { ...extraParams, is_root: true }
    super.reloadData(params)
  }

  filterData(data: Tag[]) {
    if (!this.nameFilter?.length) {
      return data.filter((tag) => !tag.parent)
    }

    // When filtering by name, exclude children if their parent is also present
    const availableIds = new Set(data.map((tag) => tag.id))
    return data.filter((tag) => !tag.parent || !availableIds.has(tag.parent))
  }

  protected override getSelectableIDs(tags: Tag[]): number[] {
    const ids: number[] = []
    for (const tag of tags.filter(Boolean)) {
      if (tag.id != null) {
        ids.push(tag.id)
      }
      if (Array.isArray(tag.children) && tag.children.length) {
        ids.push(...this.getSelectableIDs(tag.children))
      }
    }
    return ids
  }

  mergeSelectedTags(): void {
    if (!this.hasExplicitSelection) return

    const sourceIds = Array.from(this.selectedObjects)
    this.tagService
      .list(1, 100000)
      .pipe(takeUntil(this.unsubscribeNotifier))
      .subscribe({
        next: (result) => {
          const tags = this.flattenTags(result.results)
          const sources = tags.filter((tag) => sourceIds.includes(tag.id))
          if (sources.length !== sourceIds.length) {
            this.toastService.showError(
              $localize`Could not load the selected tags for merging.`
            )
            return
          }

          const modal = this.modalService.open(TagMergeDialogComponent, {
            backdrop: 'static',
          })
          const dialog = modal.componentInstance as TagMergeDialogComponent
          dialog.tags = tags
          dialog.sourceTags = sources
          dialog.mergeRequested
            .pipe(takeUntil(this.unsubscribeNotifier))
            .subscribe((targetId) => {
              const sourceTagIds = sourceIds.filter((id) => id !== targetId)
              if (!sourceTagIds.length) return

              dialog.buttonsEnabled.set(false)
              this.tagService
                .mergeTags(targetId, sourceTagIds)
                .pipe(takeUntil(this.unsubscribeNotifier))
                .subscribe({
                  next: () => {
                    modal.close()
                    this.toastService.showSuccess(
                      $localize`Tags merged successfully.`
                    )
                    this.reloadData()
                  },
                  error: (error) => {
                    dialog.buttonsEnabled.set(true)
                    this.toastService.showError(
                      $localize`Error merging tags.`,
                      error
                    )
                  },
                })
            })
        },
        error: (error) => {
          this.toastService.showError(
            $localize`Error loading tags for merging.`,
            error
          )
        },
      })
  }

  private flattenTags(tags: Tag[]): Tag[] {
    const flattened: Tag[] = []
    const seenIds = new Set<number>()
    const visit = (tag: Tag) => {
      if (tag.id == null || !seenIds.has(tag.id)) {
        flattened.push(tag)
        if (tag.id != null) seenIds.add(tag.id)
      }
      tag.children?.forEach(visit)
    }

    tags.forEach(visit)
    return flattened
  }
}
