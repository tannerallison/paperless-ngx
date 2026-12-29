import { TestBed } from '@angular/core/testing'
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap'
import { Tag } from 'src/app/data/tag'
import { TagMergeDialogComponent } from './tag-merge-dialog.component'

describe('TagMergeDialogComponent', () => {
  let component: TagMergeDialogComponent

  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [TagMergeDialogComponent],
      providers: [
        {
          provide: NgbActiveModal,
          useValue: { dismiss: jest.fn(), close: jest.fn() },
        },
      ],
    })

    const fixture = TestBed.createComponent(TagMergeDialogComponent)
    component = fixture.componentInstance
    component.tags = [
      { id: 1, name: 'Source one' } as Tag,
      { id: 2, name: 'Source two' } as Tag,
      { id: 3, name: 'Target' } as Tag,
    ]
    component.sourceTags = component.tags.slice(0, 2)
    fixture.detectChanges()
  })

  it('should allow a selected source tag to be the target and remove it from sources', () => {
    const mergeRequested = jest.fn()
    component.mergeRequested.subscribe(mergeRequested)

    expect(component.targetTags.map((tag) => tag.id)).toEqual([1, 2, 3])
    expect(component.sourceTagsToMerge.map((tag) => tag.id)).toEqual([1, 2])

    component.targetTagId = 1
    expect(component.sourceTagsToMerge.map((tag) => tag.id)).toEqual([2])
    component.merge()
    expect(mergeRequested).toHaveBeenCalledWith(1)

    component.targetTagId = 2
    expect(component.sourceTagsToMerge.map((tag) => tag.id)).toEqual([1])
    component.targetTagId = 3
    expect(component.sourceTagsToMerge.map((tag) => tag.id)).toEqual([1, 2])
    component.merge()
    expect(mergeRequested).toHaveBeenLastCalledWith(3)
  })

  it('should not allow merging when the target is the only selected tag', () => {
    component.sourceTags = [component.tags[0]]
    component.targetTagId = component.tags[0].id
    const mergeRequested = jest.fn()
    component.mergeRequested.subscribe(mergeRequested)

    expect(component.sourceTagsToMerge).toEqual([])
    expect(component.canMerge).toBe(false)
    component.merge()

    expect(mergeRequested).not.toHaveBeenCalled()
  })
})