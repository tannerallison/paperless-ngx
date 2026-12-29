import {
  Component,
  EventEmitter,
  Input,
  Output,
  inject,
  signal,
} from '@angular/core'
import { FormsModule } from '@angular/forms'
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap'
import { Tag } from 'src/app/data/tag'
import { SelectComponent } from '../input/select/select.component'

@Component({
  selector: 'pngx-tag-merge-dialog',
  templateUrl: './tag-merge-dialog.component.html',
  imports: [FormsModule, SelectComponent],
})
export class TagMergeDialogComponent {
  readonly activeModal = inject(NgbActiveModal)

  @Input() tags: Tag[] = []
  @Input() sourceTags: Tag[] = []
  @Output() mergeRequested = new EventEmitter<number>()

  readonly buttonsEnabled = signal(true)
  targetTagId: number | null = null

  get targetTags(): Tag[] {
    return this.tags
  }

  get sourceTagsToMerge(): Tag[] {
    return this.sourceTags.filter((tag) => tag.id !== this.targetTagId)
  }

  get canMerge(): boolean {
    return (
      this.targetTagId != null &&
      this.sourceTagsToMerge.length > 0 &&
      this.buttonsEnabled()
    )
  }

  cancel(): void {
    this.activeModal.close()
  }

  merge(): void {
    const targetTagId = this.targetTagId
    if (targetTagId == null || !this.canMerge) return
    this.mergeRequested.emit(targetTagId)
  }
}