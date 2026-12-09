import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import {
  ImportarResponse,
  ProximoResponse,
  ResponderResponse,
  UserStatus,
} from '../models/flashcard.models';

@Injectable({ providedIn: 'root' })
export class FlashcardService {
  private http = inject(HttpClient);
  // Em dev com proxy ou mesmo domínio via Nginx, pode usar '/api' ou 'http://localhost:8000/api'
  private apiUrl = '/api_memorize';

  private opts = { withCredentials: true };

  me(): Observable<{ status: UserStatus }> {
    return this.http.get<{ status: UserStatus }>(`${this.apiUrl}/me`, this.opts);
  }

  login(username: string, password: string): Observable<{ ok: boolean; status: UserStatus }> {
    return this.http.post<{ ok: boolean; status: UserStatus }>(
      `${this.apiUrl}/login`,
      { username, password },
      this.opts
    );
  }

  register(username: string, password: string): Observable<{ ok: boolean; status: UserStatus }> {
    return this.http.post<{ ok: boolean; status: UserStatus }>(
      `${this.apiUrl}/register`,
      { username, password },
      this.opts
    );
  }

  logout(): Observable<{ ok: boolean }> {
    return this.http.post<{ ok: boolean }>(`${this.apiUrl}/logout`, {}, this.opts);
  }

  proximo(): Observable<ProximoResponse> {
    return this.http.get<ProximoResponse>(`${this.apiUrl}/proximo`, this.opts);
  }

  responder(en: string, resposta: string): Observable<ResponderResponse> {
    return this.http.post<ResponderResponse>(
      `${this.apiUrl}/responder`,
      { en, resposta },
      this.opts
    );
  }

  adicionarPalavra(en: string, pt: string[]): Observable<{ ok: boolean; status: UserStatus }> {
    return this.http.post<{ ok: boolean; status: UserStatus }>(
      `${this.apiUrl}/palavras`,
      { en, pt },
      this.opts
    );
  }

  importarJson(file: File): Observable<ImportarResponse> {
    const formData = new FormData();
    formData.append('arquivo', file);
    return this.http.post<ImportarResponse>(`${this.apiUrl}/importar`, formData, this.opts);
  }
}