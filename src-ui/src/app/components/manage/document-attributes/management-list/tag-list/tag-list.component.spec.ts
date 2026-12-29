import { DatePipe } from '@angular/common'
import { provideHttpClient, withInterceptorsFromDi } from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { EventEmitter } from '@angular/core'
import { ComponentFixture, TestBed } from '@angular/core/testing'
import { FormsModule, ReactiveFormsModule } from '@angular/forms'
import { NgbModal, NgbPaginationModule } from '@ng-bootstrap/ng-bootstrap'
import { of } from 'rxjs'
import { IfPermissionsDirective } from 'src/app/directives/if-permissions.directive'
import { SortableDirective } from 'src/app/directives/sortable.directive'
import { TagService } from 'src/app/services/rest/tag.service'
import { PageHeaderComponent } from '../../../../common/page-header/page-header.component'
import { TagListComponent } from './tag-list.component'

describe('TagListComponent', () => {
  let component: TagListComponent
  let fixture: ComponentFixture<TagListComponent>
  let tagService: TagService
  let listFilteredSpy: jest.SpyInstance

  beforeEach(async () => {
    TestBed.configureTestingModule({
      imports: [
        NgbPaginationModule,
        FormsModule,
        ReactiveFormsModule,
        TagListComponent,
        SortableDirective,
        PageHeaderComponent,
        IfPermissionsDirective,
      ],
      providers: [
        DatePipe,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    }).compileComponents()

    tagService = TestBed.inject(TagService)
    listFilteredSpy = jest.spyOn(tagService, 'listFiltered').mockReturnValue(
      of({
        count: 3,
        results: [
          {
            id: 1,
            name: 'Tag1',
          },
          {
            id: 2,
            name: 'Tag2',
          },
          {
            id: 3,
            name: 'Tag3',
          },
        ],
      })
    )
    fixture = TestBed.createComponent(TagListComponent)
    component = fixture.componentInstance
    fixture.detectChanges()
  })

  // Tests are included in management-list.component.spec.ts

  it('should use correct delete message', () => {
    expect(component.getDeleteMessage({ id: 1, name: 'Tag1' })).toEqual(
      'Do you really want to delete the tag "Tag1"?'
    )
  })

  it('should omit matching children from top level when their parent is present', () => {
    const tags = [
      {
        id: 1,
        name: 'Tag1',
        parent: null,
        children: [{ id: 2, name: 'Tag2', parent: 1 }],
      },
      { id: 2, name: 'Tag2', parent: 1 },
      { id: 3, name: 'Tag3', parent: null },
    ]
    component['_nameFilter'] = null // Simulate empty name filter
    const filtered = component.filterData(tags as any)
    expect(filtered).toHaveLength(2)
    expect(filtered.find((t) => t.id === 2)).toBeUndefined()

    component['_nameFilter'] = 'Tag2' // Simulate non-empty name filter
    const filteredWithName = component.filterData(tags as any)
    expect(filteredWithName).toHaveLength(2)
    expect(filteredWithName.find((t) => t.id === 2)).toBeUndefined()
    expect(
      filteredWithName
        .find((t) => t.id === 1)
        ?.children?.some((c) => c.id === 2)
    ).toBe(true)
  })

  it('should request only parent tags when no name filter is applied', () => {
    expect(tagService.listFiltered).toHaveBeenCalledWith(
      1,
      25,
      undefined,
      undefined,
      undefined,
      true,
      { is_root: true }
    )
  })

  it('should include child tags when a name filter is applied', () => {
    listFilteredSpy.mockClear()
    component['_nameFilter'] = 'Tag'
    component.reloadData()
    expect(tagService.listFiltered).toHaveBeenCalledWith(
      1,
      25,
      undefined,
      undefined,
      'Tag',
      true,
      null
    )
  })

  it('should include child tags when selecting all', () => {
    const parent = {
      id: 10,
      name: 'Parent',
      children: [
        {
          id: 11,
          name: 'Child',
        },
      ],
    }

    component.data.set([parent as any])
    component.selectPage()

    expect(component.selectedObjects.has(10)).toBe(true)
    expect(component.selectedObjects.has(11)).toBe(true)

    component.clearSelection()
    expect(component.selectedObjects.size).toBe(0)
  })

  it('should not send the selected target as a merge source', () => {
    const tags = [
      { id: 1, name: 'Source one' },
      { id: 2, name: 'Selected target' },
      { id: 3, name: 'Other target' },
    ]
    jest.spyOn(tagService, 'list').mockReturnValue(of({ results: tags } as any))
    const mergeRequested = new EventEmitter<number>()
    const modal = {
      componentInstance: {
        buttonsEnabled: { set: jest.fn() },
        mergeRequested,
      },
      close: jest.fn(),
    }
    jest.spyOn(TestBed.inject(NgbModal), 'open').mockReturnValue(modal as any)
    const mergeTagsSpy = jest
      .spyOn(tagService, 'mergeTags')
      .mockReturnValue(of({ result: 'ok' }))

    component.selectedObjects = new Set([1, 2])
    component.mergeSelectedTags()
    mergeRequested.emit(2)

    expect(mergeTagsSpy).toHaveBeenCalledWith(2, [1])
  })

  it('should deduplicate nested tags while preserving descendants of duplicate tags', () => {
    const tags = [
      {
        id: 1,
        name: 'Tag A',
        children: [{ id: 2, name: 'Tag B', children: [] }],
      },
      {
        id: 2,
        name: 'Tag B',
        children: [{ id: 3, name: 'Tag C' }],
      },
    ]
    jest.spyOn(tagService, 'list').mockReturnValue(of({ results: tags } as any))
    const mergeRequested = new EventEmitter<number>()
    const modal = {
      componentInstance: {
        buttonsEnabled: { set: jest.fn() },
        mergeRequested,
      },
      close: jest.fn(),
    }
    jest.spyOn(TestBed.inject(NgbModal), 'open').mockReturnValue(modal as any)
    const mergeTagsSpy = jest
      .spyOn(tagService, 'mergeTags')
      .mockReturnValue(of({ result: 'ok' }))

    component.selectedObjects = new Set([2, 3])
    component.mergeSelectedTags()
    mergeRequested.emit(2)

    expect(modal.componentInstance).toMatchObject({
      tags: [
        { id: 1, name: 'Tag A' },
        { id: 2, name: 'Tag B' },
        { id: 3, name: 'Tag C' },
      ],
      sourceTags: [
        { id: 2, name: 'Tag B' },
        { id: 3, name: 'Tag C' },
      ],
    })
    expect(mergeTagsSpy).toHaveBeenCalledWith(2, [3])
  })

  it('should load selected nested tags even when the cached tag list is stale', () => {
    const httpTestingController = TestBed.inject(HttpTestingController)
    tagService.listAll().subscribe()
    httpTestingController
      .expectOne(
        (request) =>
          request.method === 'GET' &&
          request.params.get('page_size') === '100000'
      )
      .flush({ count: 1, results: [{ id: 1, name: 'Tag A', children: [] }] })

    const mergeRequested = new EventEmitter<number>()
    const modal = {
      componentInstance: {
        buttonsEnabled: { set: jest.fn() },
        mergeRequested,
      },
      close: jest.fn(),
    }
    jest.spyOn(TestBed.inject(NgbModal), 'open').mockReturnValue(modal as any)

    component.selectedObjects = new Set([2, 3])
    component.mergeSelectedTags()

    httpTestingController
      .expectOne(
        (request) =>
          request.method === 'GET' &&
          request.params.get('page_size') === '100000'
      )
      .flush({
        count: 1,
        results: [
          {
            id: 1,
            name: 'Tag A',
            children: [
              {
                id: 2,
                name: 'Tag B',
                children: [{ id: 3, name: 'Tag C' }],
              },
            ],
          },
        ],
      })

    expect(modal.componentInstance).toMatchObject({
      tags: [
        { id: 1, name: 'Tag A' },
        { id: 2, name: 'Tag B' },
        { id: 3, name: 'Tag C' },
      ],
      sourceTags: [
        { id: 2, name: 'Tag B' },
        { id: 3, name: 'Tag C' },
      ],
    })

    mergeRequested.emit(2)
    httpTestingController
      .expectOne(
        (request) =>
          request.method === 'POST' && request.url.endsWith('/tags/2/merge/')
      )
      .flush({ result: 'ok' })
  })

  it('should not merge when a selected tag is missing from the fresh list', () => {
    jest
      .spyOn(tagService, 'list')
      .mockReturnValue(of({ results: [{ id: 1, name: 'Visible tag' }] } as any))
    const modalOpenSpy = jest.spyOn(TestBed.inject(NgbModal), 'open')

    component.selectedObjects = new Set([1, 2])
    component.mergeSelectedTags()

    expect(modalOpenSpy).not.toHaveBeenCalled()
  })

  it('should not send a merge request when the target is the only selected tag', () => {
    const tags = [{ id: 1, name: 'Selected target' }]
    jest.spyOn(tagService, 'list').mockReturnValue(of({ results: tags } as any))
    const mergeRequested = new EventEmitter<number>()
    const modal = {
      componentInstance: {
        buttonsEnabled: { set: jest.fn() },
        mergeRequested,
      },
      close: jest.fn(),
    }
    jest.spyOn(TestBed.inject(NgbModal), 'open').mockReturnValue(modal as any)
    const mergeTagsSpy = jest
      .spyOn(tagService, 'mergeTags')
      .mockReturnValue(of({ result: 'ok' }))

    component.selectedObjects = new Set([1])
    component.mergeSelectedTags()
    mergeRequested.emit(1)

    expect(mergeTagsSpy).not.toHaveBeenCalled()
  })
})
