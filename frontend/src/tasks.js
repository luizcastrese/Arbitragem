// "O que eu faço agora?" no acerto de saída. Uma função pura: recebe o caso e
// devolve uma única tarefa para a pessoa que está olhando. Nada aqui muda o
// procedimento; o estado vem sempre do backend.

// Os documentos que mais pesam na conta. Os demais itens do checklist
// continuam disponíveis, recolhidos.
export const ESSENTIAL_ITEMS = ['contrato', 'chaves', 'vistoria_entrada', 'vistoria_saida', 'caucao', 'extrato_caucao']
const ESSENTIAL_COPY = {
  contrato: ['Envie o contrato de locação',
    'Dele saem o aluguel, a caução, a multa e quem paga cada conta. Se ele não disser que os débitos podem ser descontados da caução, vocês dois podem autorizar isso aqui.'],
  chaves: ['Envie o comprovante da entrega das chaves',
    'Mostra até que dia o aluguel é devido. Serve o termo, um recibo ou o print da mensagem que confirma a data.'],
  vistoria_entrada: ['Envie a vistoria de entrada',
    'Mostra como o imóvel estava antes. É o que separa dano novo de problema antigo.'],
  vistoria_saida: ['Envie a vistoria de saída',
    'Mostra como o imóvel foi devolvido. Comparada com a de entrada, ajuda a dizer o que pode ser cobrado.'],
  caucao: ['Envie o comprovante da caução',
    'Mostra quanto foi pago e quando. Serve o recibo, o comprovante do Pix ou do depósito.'],
  extrato_caucao: ['Envie o extrato da conta da caução',
    'Mostra quanto a caução rendeu. O rendimento é do inquilino, e sem esse número a conta fica em aberto. Quem guardou o dinheiro pode pedir o extrato ao banco.']
}
export const PHASES = ['Documentos', 'Conta', 'Proposta', 'Acordo']

const LINKED = new Set(['apresentado', 'contestado', 'insuficiente', 'aguardando_resposta'])
const SETTLED = (status) => LINKED.has(status) || status === 'nao_se_aplica'

function other(party) { return party === 'claimant' ? 'respondent' : 'claimant' }

export function latestRound(caseData) {
  const rounds = caseData?.conciliation_rounds || []
  return rounds[rounds.length - 1] || null
}

export function agreedRound(caseData) {
  return (caseData?.conciliation_rounds || []).find((round) => round.agreement?.complete) || null
}

// Quem paga quanto a quem. O valor só sai da memória travada ou da proposta
// revisada aceita; na dúvida (saldo aberto, cenários alternativos) é null.
export function settlement(caseData, round) {
  const scenarios = caseData?.locked_manifest?.rental_memory?.scenarios || []
  const revision = round?.rental_revision
  const net = revision ? revision.revised_net : scenarios.length === 1 ? scenarios[0].net : null
  const tenant = revision?.tenant || scenarios[0]?.tenant
  if (net === null || net === undefined || (tenant !== 'claimant' && tenant !== 'respondent')) return null
  const cents = Number(net)
  if (cents === 0) return { cents: 0, payer: null, payee: null }
  return cents > 0
    ? { cents, payer: other(tenant), payee: tenant }
    : { cents: -cents, payer: tenant, payee: other(tenant) }
}

export function essentialsMissing(caseData, view, skipped = []) {
  const skip = new Set(skipped)
  return ESSENTIAL_ITEMS
    .map((key) => (view?.checklist || []).find((item) => item.key === key))
    .filter((item) => item && !SETTLED(item.status) && !skip.has(item.key))
}

export function documentsToAnswer(caseData, me) {
  return (caseData.documents || []).filter((document) => (
    document.counterparty === me && !document.admitted
      && (!document.acknowledged_at || document.response_status === 'pending')
  ))
}

function relationNote(caseData, me) {
  const tenant = caseData.pathway?.tenant_party
  if (!tenant) return ''
  return `Você está como ${tenant === me ? 'inquilino' : 'proprietário'} neste acerto. Se estiver errado, troque em “Participação e termos” antes de aceitar. `
}

function draftTask(caseData, view, me, skipped) {
  const you = other(me)
  const theirName = caseData[you]
  const invited = (caseData.participants || []).some((p) => p.role === you)
    || (caseData.invitations || []).some((i) => i.role === you && i.status === 'pending')
  const joined = (caseData.participants || []).some((p) => p.role === you)
  const ready = Boolean(caseData.submission?.[me]?.ready)
  const toAnswer = documentsToAnswer(caseData, me)
  const invite = {
    key: 'convidar', who: 'me',
    title: `Convide ${theirName}`,
    text: 'Mande o link pelo WhatsApp ou por e-mail. Enquanto a outra pessoa não entra, você já pode ir enviando os documentos.'
  }

  if (!caseData.consent?.[me]?.accepted) {
    return {
      key: 'aderir', who: 'me', title: 'Confirme que você quer participar',
      text: `${relationNote(caseData, me)}Informe seu CPF ou CNPJ e aceite os termos. Isso não é aceitar nenhum valor: a proposta vem depois, e você decide.`
    }
  }
  if (!invited && !skipped.includes('convidar')) return invite
  if (toAnswer.length) {
    return {
      key: 'responder', who: 'me', count: toAnswer.length,
      title: toAnswer.length === 1 ? `Veja o documento que ${theirName} enviou` : `Veja os ${toAnswer.length} documentos que ${theirName} enviou`,
      text: 'Leia e diga se concorda ou se quer contestar algum. Sem a sua resposta, a conta não começa.'
    }
  }
  if (!ready) {
    const missing = essentialsMissing(caseData, view, skipped)
    if (missing.length) {
      return {
        key: 'enviar', who: 'me', item: missing[0], left: missing.length,
        title: ESSENTIAL_COPY[missing[0].key][0], text: ESSENTIAL_COPY[missing[0].key][1]
      }
    }
    if (!(caseData.documents || []).length) {
      return {
        key: 'enviar', who: 'me', item: null, left: 0, title: 'Envie pelo menos um documento',
        text: 'Sem nenhum documento não há o que calcular. Comece pelo contrato, se tiver.'
      }
    }
    return {
      key: 'concluir', who: 'me', title: 'Já enviou tudo?',
      text: 'Quando os dois disserem que sim, os documentos são travados e a Valinor faz a conta. Depois disso não dá para incluir mais nada.'
    }
  }
  if (!invited) return invite
  const reasons = []
  if (!joined) reasons.push('aceitar o convite')
  if (!caseData.consent?.[you]?.accepted) reasons.push('confirmar a participação')
  if (documentsToAnswer(caseData, you).length) reasons.push('responder aos seus documentos')
  if (!caseData.submission?.[you]?.ready) reasons.push('dizer que já enviou tudo')
  return {
    key: 'esperar', who: 'other', reasons, title: `Agora é com ${theirName}`,
    text: reasons.length
      ? `Falta ${reasons.length > 1 ? `${reasons.slice(0, -1).join(', ')} e ${reasons[reasons.length - 1]}` : reasons[0]}. Avisamos você por e-mail quando houver novidade.`
      : 'Os dois já enviaram tudo. A Valinor vai travar os documentos e começar a conta.'
  }
}

export function currentTask(caseData, view, me, skipped = []) {
  if (!caseData || !me) return null
  const status = String(caseData.status || '')
  const you = other(me)
  const theirName = caseData[you]
  const agreed = agreedRound(caseData)
  const term = caseData.decision_record
    ? 'O termo em PDF está logo abaixo.'
    : 'A Valinor está preparando o termo em PDF.'
  if (agreed || status === 'agreement') {
    return {
      key: 'acordo', who: 'done', phase: 3, title: 'Acordo fechado',
      text: `Os dois aceitaram a mesma proposta. ${term}`
    }
  }
  if (status === 'withdrawn' || caseData.procedure_conclusion === 'withdrawn') {
    return {
      key: 'encerrado', who: 'done', phase: 3, title: 'O acerto foi encerrado sem acordo',
      text: 'O documento final reúne tudo o que foi enviado e dito, para você usar onde preferir.'
    }
  }
  if (view?.proposal_accepted_by_both) {
    return {
      key: 'acordo', who: 'done', phase: 3, title: 'Acordo fechado',
      text: `Os dois aceitaram a proposta final. ${term}`
    }
  }
  if (status === 'draft' && !caseData.manifest_locked) return { phase: 0, ...draftTask(caseData, view, me, skipped) }

  const round = latestRound(caseData)
  if (status === 'conciliation' && round) {
    const mine = round.agreement?.responses?.[me]
    const proposal = Boolean(round.possible_terms?.length)
    if (proposal && !mine && !round.party_positions?.[me]) {
      const refused = round.agreement?.responses?.[you]?.accepted === false
      return {
        key: 'proposta', who: 'me', phase: 2,
        title: refused ? `${theirName} recusou. Falta a sua resposta` : 'Há uma proposta para você responder',
        text: refused
          ? 'Com a recusa, esta proposta não fecha acordo. Diga o que você acha dela ou peça uma proposta sem os itens em discussão. Depois da sua resposta, a Valinor segue para o próximo passo.'
          : 'Confira a conta item por item. Depois aceite, recuse ou diga com o que não concorda. Só vira acordo se os dois aceitarem.'
      }
    }
    // Quem aceitou ainda precisa falar se a outra pessoa recusou ou respondeu
    // outra coisa: sem a posição das duas partes, o procedimento não anda.
    const theirs = round.agreement?.responses?.[you]
    const declined = theirs?.accepted === false || Boolean(round.party_positions?.[you])
    if (mine?.accepted && declined && !round.party_positions?.[me]) {
      return {
        key: 'posicao', who: 'me', phase: 2,
        title: theirs?.accepted === false ? `${theirName} não aceitou a proposta` : `${theirName} respondeu sem aceitar`,
        text: 'Diga se você muda alguma coisa ou se não tem nada a acrescentar. Depois disso, a Valinor tenta de novo ou prepara uma proposta final.'
      }
    }
    if (mine?.accepted && !declined) {
      return {
        key: 'esperar', who: 'other', phase: 2, reasons: ['responder à proposta'], title: `Você aceitou. Agora é com ${theirName}`,
        text: 'O acordo se fecha quando a outra pessoa aceitar a mesma proposta. Avisamos você por e-mail.'
      }
    }
    if (!mine && !round.party_positions?.[me]) {
      return {
        key: 'posicao', who: 'me', phase: 2, title: 'Diga o que você acha da conta',
        text: 'Ainda não dá para propor um valor fechado. Veja o que falta na conta e escreva a sua posição, ou diga que não tem nada a acrescentar.'
      }
    }
    if (!round.party_positions?.[you]) {
      return {
        key: 'esperar', who: 'other', phase: 2, reasons: ['responder nesta rodada'], title: `Agora é com ${theirName}`,
        text: 'Sua resposta ficou registrada. Quando a outra pessoa responder, a Valinor segue para o próximo passo.'
      }
    }
  }
  if (caseData.decision_record) {
    const decided = caseData.decision_record.outcome?.kind === 'decision'
    // Aceite de uma versão superada não conta: só vale o da proposta vigente.
    const current = caseData.attestation?.attestation_hash
    const accepted = (caseData.decision_acceptances || [])
      .some((item) => item.party === me && current && item.attestation_hash === current)
    if (decided && accepted) {
      return {
        key: 'esperar', who: 'other', phase: 2, reasons: ['responder à proposta final'], title: `Você aceitou. Agora é com ${theirName}`,
        text: 'O acordo se fecha quando a outra pessoa aceitar a mesma proposta.'
      }
    }
    return decided ? {
      key: 'final', who: 'me', phase: 2, title: 'Veja a proposta final',
      text: 'Ela não obriga ninguém. Leia os motivos e decida se aceita, logo abaixo. Se os dois aceitarem, vira acordo.'
    } : {
      key: 'encerrado', who: 'done', phase: 3, title: 'O acerto terminou sem proposta',
      text: 'Faltou prova ou dado para propor um valor com segurança. O documento final diz o que faltou.'
    }
  }
  if (status === 'system_failure' || caseData.procedure_conclusion === 'system_failure') {
    return {
      key: 'falha', who: 'valinor', phase: 1, title: 'Tivemos um problema neste acerto',
      text: 'O que vocês enviaram continua guardado. Atualize a página daqui a pouco; se continuar assim, escreva para o contato no rodapé.'
    }
  }
  const computing = !caseData.locked_manifest?.rental_memory || !round
  return {
    key: 'valinor', who: 'valinor', phase: computing ? 1 : 2,
    title: computing ? 'A Valinor está fazendo a conta' : 'A Valinor está preparando o próximo passo',
    text: 'Pode levar alguns minutos. Você pode fechar esta página: avisamos por e-mail quando for a sua vez.'
  }
}
