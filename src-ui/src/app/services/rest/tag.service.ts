import { Injectable } from '@angular/core'
import { Observable } from 'rxjs'
import { Tag } from 'src/app/data/tag'
import { AbstractNameFilterService } from './abstract-name-filter-service'

@Injectable({
  providedIn: 'root',
})
export class TagService extends AbstractNameFilterService<Tag> {
  constructor() {
    super()
    this.resourceName = 'tags'
  }

  mergeTags(targetId: number, sources: number[]): Observable<{ result: string }> {
    this.clearCache()
    return this.http.post<{ result: string }>(
      this.getResourceUrl(targetId, 'merge'),
      { sources }
    )
  }
}
