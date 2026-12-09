import { Component, OnInit, inject, ViewChild, ElementRef, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';
import { FlashcardService } from './flashcard.service';
import { FlashcardItem, UserStatus } from '../models/flashcard.models';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './app.html',
  styleUrl: './app.css',
})
export class AppComponent implements OnInit {
  private api = inject(FlashcardService);
  private cdr = inject(ChangeDetectorRef);

  @ViewChild('respInput') respInput?: ElementRef<HTMLInputElement>;
  @ViewChild('btnAcao') btnAcao?: ElementRef<HTMLButtonElement>;

  autenticado = false;
  authUser = '';
  authPass = '';
  authErro = '';

  status: UserStatus | null = null;
  cardAtual: FlashcardItem | null = null;
  resposta = '';
  aguardandoProximo = false;
  enviando = false;
  bloqueadoAte = 0;
  feedbackMsg = '';
  feedbackTipo: '' | 'ok' | 'erro' = '';

  modalAberto = false;
  novoEn = '';
  novoPt = '';

  get textoModo(): string {
    if (!this.status || this.status.total === 0) return 'NENHUMA PALAVRA CARREGADA';
    if (this.status.todas_aprendidas) return 'TODAS APRENDIDAS — MODO REVISÃO GERAL';
    return 'MODO APRENDIZADO';
  }

  get pontosTexto(): string {
    if (!this.cardAtual) {
      return this.autenticado ? "Clique em 'Importar JSON' acima" : '';
    }
    const { verdes, amarelos } = this.cardAtual;
    if (amarelos > 0) {
      const bolinhas = '● '.repeat(Math.min(amarelos, 10)).trim();
      const extra = amarelos > 10 ? ` +${amarelos - 10}` : '';
      const sufixo = amarelos > 1 ? 's' : '';
      return `${bolinhas}${extra} (${amarelos} amarelo${sufixo})`;
    }
    const cheias = '●'.repeat(verdes);
    const vazias = '○'.repeat(10 - verdes);
    return `${cheias}${vazias}  (${verdes}/10)`;
  }

  ngOnInit(): void {
    this.api.me().subscribe({
      next: (res: { status: UserStatus }) => {
        this.status = res.status;
        this.autenticado = true;
        this.cdr.markForCheck();
        this.carregarProximo();
      },
      error: () => {
        this.autenticado = false;
        this.cdr.markForCheck();
      },
    });
  }

  onAuthKeyDown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      this.autenticar('login');
    }
  }

  autenticar(acao: 'login' | 'register'): void {
    this.authErro = '';
    const req$ =
      acao === 'login'
        ? this.api.login(this.authUser, this.authPass)
        : this.api.register(this.authUser, this.authPass);

    req$.subscribe({
      next: (res: { ok: boolean; status: UserStatus }) => {
        this.status = res.status;
        this.authPass = '';
        this.autenticado = true;
        this.cdr.markForCheck();
        this.carregarProximo();
      },
      error: (err: { error?: { detail?: string } }) => {
        this.authErro = err?.error?.detail || 'Erro ao autenticar.';
        this.cdr.markForCheck();
      },
    });
  }

  sair(): void {
    this.api.logout().subscribe({
      next: () => {
        this.autenticado = false;
        this.cardAtual = null;
        this.status = null;
        this.cdr.markForCheck();
      },
    });
  }

  carregarProximo(): void {
    this.api
      .proximo()
      .pipe(
        finalize(() => {
          this.enviando = false;
          this.cdr.markForCheck();
        })
      )
      .subscribe({
        next: (res: { status: UserStatus; card: FlashcardItem | null }) => {
          this.status = res.status;
          this.cardAtual = res.card;
          this.aguardandoProximo = false;
          this.bloqueadoAte = Date.now() + 250;
          this.resposta = '';
          this.feedbackMsg = '';
          this.feedbackTipo = '';
          this.cdr.markForCheck();
          setTimeout(() => {
            this.respInput?.nativeElement.focus();
          }, 30);
        },
        error: (err: { status?: number }) => {
          if (err?.status === 401) {
            this.autenticado = false;
          } else {
            this.feedbackMsg = `Erro ao carregar próxima palavra (${err?.status ?? 'rede'}).`;
            this.feedbackTipo = 'erro';
          }
          this.cdr.markForCheck();
        },
      });
  }

  onKeyDownInput(event: KeyboardEvent): void {
    if (event.key !== 'Enter' || event.isComposing) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();

    if (!this.cardAtual || this.aguardandoProximo || this.enviando) return;
    if (Date.now() < this.bloqueadoAte) return;

    const valorAtual = (this.respInput?.nativeElement.value ?? this.resposta).trim();
    if (!valorAtual) {
      this.feedbackMsg = 'Digite uma tradução antes de verificar.';
      this.feedbackTipo = 'erro';
      return;
    }

    this.enviarResposta(valorAtual);
  }

  onBotaoClick(): void {
    if (!this.cardAtual || this.enviando) return;
    if (Date.now() < this.bloqueadoAte) return;

    if (this.aguardandoProximo) {
      this.btnAcao?.nativeElement.blur();
      this.carregarProximo();
      return;
    }

    const valorAtual = (this.respInput?.nativeElement.value ?? this.resposta).trim();
    if (!valorAtual) {
      this.feedbackMsg = 'Digite uma tradução antes de verificar.';
      this.feedbackTipo = 'erro';
      this.respInput?.nativeElement.focus();
      return;
    }

    this.enviarResposta(valorAtual);
  }

  private enviarResposta(valor: string): void {
    if (!this.cardAtual || this.enviando) return;

    this.enviando = true;
    this.feedbackMsg = '';
    this.feedbackTipo = '';
    this.cdr.markForCheck();

    this.api
      .responder(this.cardAtual.en, valor)
      .pipe(
        finalize(() => {
          this.enviando = false;
          this.cdr.markForCheck();
        })
      )
      .subscribe({
        next: (res: {
          acertou: boolean;
          exato: boolean;
          alvo: string;
          traducoes: string[];
          verdes: number;
          amarelos: number;
          status: UserStatus;
        }) => {
          this.cardAtual = {
            ...this.cardAtual!,
            verdes: res.verdes,
            amarelos: res.amarelos,
          };
          this.status = res.status;

          const trads = res.traducoes.join(', ');
          if (res.acertou) {
            this.feedbackMsg = res.exato
              ? `Correto! (${trads})`
              : `Correto (aproximado)! Tradução: ${trads}`;
            this.feedbackTipo = 'ok';
          } else {
            this.feedbackMsg = `Errado! Tradução esperada: ${trads}`;
            this.feedbackTipo = 'erro';
          }
          this.aguardandoProximo = true;
          this.bloqueadoAte = Date.now() + 200;
          this.cdr.markForCheck();
        },
        error: (err: { status?: number; error?: { detail?: string } }) => {
          if (err?.status === 401) {
            this.autenticado = false;
            this.feedbackMsg = 'Sessão expirada. Faça login novamente.';
          } else {
            this.feedbackMsg =
              err?.error?.detail || `Falha ao verificar resposta (${err?.status ?? 'sem resposta da API'}).`;
          }
          this.feedbackTipo = 'erro';
          this.cdr.markForCheck();
        },
      });
  }

  falarPalavra(): void {
    if (!this.cardAtual || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(this.cardAtual.en);
    utter.lang = 'en-US';
    window.speechSynthesis.speak(utter);
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    if (!input.files?.length) return;
    const arquivo = input.files[0];

    this.api.importarJson(arquivo).subscribe({
      next: (res: { adicionadas: number; ignoradas: number; status: UserStatus }) => {
        this.status = res.status;
        input.value = '';
        alert(
          `Importação concluída!\nNovas: ${res.adicionadas}\nJá existentes: ${res.ignoradas}`
        );
        if (!this.cardAtual) this.carregarProximo();
      },
      error: (err: { error?: { detail?: string } }) => {
        input.value = '';
        alert('Erro ao importar: ' + (err?.error?.detail || 'arquivo inválido'));
      },
    });
  }

  abrirModal(): void {
    this.novoEn = '';
    this.novoPt = '';
    this.modalAberto = true;
  }

  fecharModal(): void {
    this.modalAberto = false;
  }

  onModalKeyDown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.isComposing) {
      event.preventDefault();
      this.salvarNovaPalavra();
    }
  }

  salvarNovaPalavra(): void {
    const en = this.novoEn.trim();
    const pt = this.novoPt
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);

    if (!en || !pt.length) {
      alert('Preencha a palavra e pelo menos uma tradução.');
      return;
    }

    this.api.adicionarPalavra(en, pt).subscribe({
      next: (res: { ok: boolean; status: UserStatus }) => {
        this.status = res.status;
        this.fecharModal();
        if (!this.cardAtual) this.carregarProximo();
      },
      error: (err: { error?: { detail?: string } }) => {
        alert('Erro: ' + (err?.error?.detail || 'não foi possível salvar'));
      },
    });
  }
}