// Display projections only: never derive answers or question boundaries from OCR prose.
const text = value => typeof value === 'string' ? value : ''
const list = value => Array.isArray(value) ? value : []
const record = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {}
const sameId = (a, b) => a != null && b != null && String(a) === String(b)

function optionsView(value) {
  if (Array.isArray(value)) {
    return {options: value.flatMap((option, index) => {
      if (typeof option === 'string') return [{label: 'ABCD'[index] || '', text: option}]
      if (typeof option?.text === 'string') return [{label: text(option.label), text: option.text}]
      return []
    }), optionsText: '', optionsFormat: 'array'}
  }
  const original = text(value)
  if (!original) return {options: [], optionsText: '', optionsFormat: 'missing'}
  // Legacy extraction stored four explicitly labeled options in one string.
  // Only split a complete, ordered set; preserve everything else verbatim.
  const lines = original.split(/\r?\n/).filter(line => line.trim())
  const matches = lines.map(line => line.match(/^\s*([A-D])[.．、:：]\s*(\S.*)$/u))
  if (matches.length === 4 && matches.every((match, index) => match && match[1] === 'ABCD'[index])) {
    return {options: matches.map(match => ({label: match[1], text: match[2]})),
      optionsText: original, optionsFormat: 'labeled_lines'}
  }
  return {options: [], optionsText: original, optionsFormat: 'text'}
}

function questionView(value, id, label, source = 'extracted') {
  const data = record(value)
  return {
    id, label: text(label), content: text(data.content), questionType: text(data.question_type),
    ...optionsView(data.options),
    standardAnswer: text(data.answer), analysis: text(data.analysis), source,
    standardAnswerStatus: !text(data.answer).trim() ? 'missing' : source === 'paper_snapshot' ? 'configured' : 'unverified',
    // API values may be Vue proxies; structuredClone cannot clone those.
    visual_content: JSON.parse(JSON.stringify(Array.isArray(record(data.visual_content).blocks) ? data.visual_content : {blocks: []})),
  }
}

/**
 * Read-only view for one OCR page. Extracted questions and unverified answers
 * remain separate from teacher-linked sheet answers and their paper snapshots.
 * An answer without a source page is explicitly scoped to its whole sheet.
 */
export function buildOCRPageReview(page, sheets = []) {
  const current = record(page), extracted = record(current.extracted)
  const questions = list(extracted.questions).flatMap((entry, index) => {
    if (!entry?.data || typeof entry.data !== 'object' || Array.isArray(entry.data)) return []
    return [questionView(entry.data, `extracted-question-${current.page_id}-${index}`, entry.label)]
  })
  const linkedAnswers = list(sheets).flatMap(sheet => {
    if (!list(sheet?.page_ids).some(id => sameId(id, current.page_id))) return []
    return list(sheet.answers).flatMap((answer, index) => {
      if (!answer || typeof answer !== 'object') return []
      const sourcePages = list(answer.source).map(source => source?.page_id).filter(id => id != null)
      if (sourcePages.length && !sourcePages.some(id => sameId(id, current.page_id))) return []
      const id = `sheet-answer-${sheet.sheet_id}-${answer.draft_id ?? index}`
      return [{id, label: text(answer.label), sheetId: sheet.sheet_id, studentName: text(sheet.student_name),
        question: questionView(answer.question, id + '-question', answer.label, 'paper_snapshot'),
        studentAnswer: text(answer.answer), observed: answer.observed === true,
        blankConfirmed: answer.blank_confirmed === true, confirmed: answer.confirmed === true,
        sourceScope: sourcePages.length ? 'page' : 'sheet'}]
    })
  })
  const unverifiedAnswers = list(extracted.answers).flatMap((answer, index) => {
    if (!answer || typeof answer.answer !== 'string') return []
    return [{id: `extracted-answer-${current.page_id}-${index}`, label: text(answer.label),
      studentAnswer: answer.answer}]
  })
  return {rawText: text(current.text), questions, linkedAnswers, unverifiedAnswers,
    notes: list(extracted.notes).filter(note => typeof note === 'string'),
    hasStructuredContent: Boolean(questions.length || linkedAnswers.length || unverifiedAnswers.length)}
}
