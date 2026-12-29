import {
  provideHttpClient,
  withInterceptorsFromDi,
} from '@angular/common/http'
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing'
import { TestBed } from '@angular/core/testing'
import { environment } from 'src/environments/environment'
import { TagService } from './tag.service'

describe('TagService tag merge', () => {
  let httpTestingController: HttpTestingController
  let service: TagService

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        TagService,
        provideHttpClient(withInterceptorsFromDi()),
        provideHttpClientTesting(),
      ],
    })

    httpTestingController = TestBed.inject(HttpTestingController)
    service = TestBed.inject(TagService)
  })

  afterEach(() => {
    httpTestingController.verify()
  })

  it('should post selected source IDs to the target merge endpoint', () => {
    service.mergeTags(3, [1, 2]).subscribe()

    const request = httpTestingController.expectOne(
      `${environment.apiBaseUrl}tags/3/merge/`
    )
    expect(request.request.method).toEqual('POST')
    expect(request.request.body).toEqual({ sources: [1, 2] })
    request.flush({ result: 'OK' })
  })
})