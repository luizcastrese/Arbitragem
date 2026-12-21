import { Check, LogIn, UserPlus } from 'lucide-react'
import { RENTAL_EXIT } from './shared.js'

// Quem abre o link do convite vê primeiro quem convidou e para quê, e só
// depois o cadastro. Valores e documentos só aparecem depois do aceite.
export default function InviteWelcome({ preview, onRegister, onLogin, onDiscard }) {
  const invite = preview?.data
  const error = preview?.error

  if (error) {
    // Só um 404 diz que o convite não vale; numa falha de rede ele pode valer.
    const gone = error.status === 404
    return (
      <section className="invite-welcome" aria-labelledby="invite-welcome-title">
        <span className="section-label">Convite</span>
        <h1 id="invite-welcome-title">{gone ? 'Este link não funciona mais' : 'Não conseguimos abrir o convite agora'}</h1>
        <p>{gone ? error.message : 'Pode ser a conexão. Se você já tem conta, entre e tente aceitar o convite por lá.'}</p>
        {gone && <p>Peça a quem convidou para usar “Reenviar” e mandar o link novo. Se você já aceitou este convite, é só entrar.</p>}
        <div className="invite-welcome-actions">
          <button type="button" className="button primary" onClick={onLogin}><LogIn size={16} /> Entrar</button>
          <button type="button" className="button ghost" onClick={onDiscard}>Ir para a página inicial</button>
        </div>
      </section>
    )
  }
  if (!invite) return <section className="invite-welcome" aria-busy="true"><p>Abrindo o convite...</p></section>

  const rental = invite.matter_framework_id === RENTAL_EXIT
  const who = invite.inviter_name
  return (
    <section className="invite-welcome" aria-labelledby="invite-welcome-title">
      <span className="section-label">{invite.invited_name ? `Convite para ${invite.invited_name}` : 'Convite'}</span>
      <h1 id="invite-welcome-title">
        {!who ? 'Você foi convidado para atuar num caso'
          : rental ? `${who} quer fechar com você o acerto da saída do imóvel`
            : `${who} convidou você para resolver uma pendência sem processo`}
      </h1>
      {rental && who && <p>Caução, aluguel, contas e reparos numa conta só, que os dois conferem item por item.</p>}
      {rental && invite.invited_relation && (
        <p>Você entra como <strong>{invite.invited_relation === 'locatário' ? 'inquilino' : 'proprietário'}</strong>. Se estiver errado, dá para corrigir antes de aceitar participar.</p>
      )}
      <ul>
        {[
          'Entrar não significa concordar com nada.',
          'Você vê tudo o que a outra pessoa enviar e pode contestar.',
          'Nenhum valor vira acordo sem o seu aceite.'
        ].map((item) => <li key={item}><Check size={17} aria-hidden="true" /> {item}</li>)}
      </ul>
      <div className="invite-welcome-email">
        Use o e-mail do convite: <strong>{invite.email_hint}</strong>
      </div>
      <div className="invite-welcome-actions">
        <button type="button" className="button primary" onClick={onRegister}><UserPlus size={16} /> Criar conta e ver o acerto</button>
        <button type="button" className="button secondary" onClick={onLogin}><LogIn size={16} /> Já tenho conta</button>
      </div>
      <small>
        O convite vale até {new Date(invite.expires_at).toLocaleDateString('pt-BR')}. Não conhece {who || 'quem enviou'}?{' '}
        <button type="button" className="link-button" onClick={onDiscard}>Ignore e saia</button>.
      </small>
    </section>
  )
}
