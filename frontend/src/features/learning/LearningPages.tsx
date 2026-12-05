import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { FORMS } from './formRegistry'
import type { Answers } from './forms'

type Criterion = Schemas['CriterionRead']

/** Practical QA missions with skill progress built from passed missions (evidence). */
export function LearningPage() {
  const { workspaceId = '' } = useParams()
  const path = { workspace_id: workspaceId }
  const missions = useQuery({
    queryKey: [...queryKeys.learning(workspaceId), 'missions'],
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/learning/missions', { params: { path } })),
  })
  const progress = useQuery({
    queryKey: [...queryKeys.learning(workspaceId), 'progress'],
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/learning/progress', { params: { path } })),
  })
  return (
    <section>
      <h1>Learning Lab</h1>
      <p className="muted">
        Short practical missions. Each answer is checked by clear rules, and the feedback says exactly what to improve.
        Pass a mission (70% or more) to earn 25 XP once.
      </p>
      <ErrorNote error={missions.error ?? progress.error} />
      {progress.data && (
        <section aria-labelledby="skills">
          <h2 id="skills">
            Your skills: {progress.data.missions_passed} of {progress.data.missions_total} missions passed
          </h2>
          <ul className="list">
            {progress.data.skills.map((s) => (
              <li key={s.skill}>
                <label>
                  {s.skill}: {s.level}% best score{s.passed ? ', passed' : ''}
                  <meter min={0} max={100} low={69} high={70} optimum={100} value={s.level} />
                </label>
              </li>
            ))}
          </ul>
        </section>
      )}
      <h2>Missions</h2>
      <ul className="list">
        {missions.data?.map((m) => (
          <li key={m.id}>
            <p>
              <Link to={`/w/${workspaceId}/learn/${m.id}`}>{m.title}</Link>{' '}
              <span className="muted">
                · {m.skill} · {m.level}
                {m.passed ? ' · passed' : m.attempts ? ` · best ${m.best_score}%` : ' · not tried yet'}
              </span>
            </p>
            <p className="muted">{m.summary}</p>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Feedback({ criteria, score, passed, xp }: { criteria: Criterion[]; score: number; passed: boolean; xp?: number }) {
  return (
    <section role="status" aria-label="Result">
      <h2>
        {passed ? 'Passed' : 'Not yet'}: {score}%
      </h2>
      {xp ? <p>+{xp} XP</p> : null}
      <ul className="list">
        {criteria.map((c) => (
          <li key={c.name}>
            <strong>
              {c.name}: {c.points}/{c.max_points}
            </strong>{' '}
            {c.feedback}
          </li>
        ))}
      </ul>
    </section>
  )
}

/** One mission: scenario, task, hints, the answer form and the graded feedback. */
export function MissionPage() {
  const { workspaceId = '', missionId = '' } = useParams()
  const queryClient = useQueryClient()
  const path = { workspace_id: workspaceId, mission_id: missionId }
  const mission = useQuery({
    queryKey: queryKeys.mission(workspaceId, missionId),
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/learning/missions/{mission_id}', { params: { path } })),
  })
  const attempt = useMutation({
    mutationFn: async (answers: Answers) =>
      unwrap(await api.POST('/api/v1/w/{workspace_id}/learning/missions/{mission_id}/attempts', { params: { path }, body: { answers } })),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.learning(workspaceId) })
      await queryClient.invalidateQueries({ queryKey: queryKeys.activityAll(workspaceId) })
    },
  })
  if (mission.error) return <ErrorNote error={mission.error} />
  if (!mission.data) return <p className="loading">Loading…</p>
  const m = mission.data
  const Form = FORMS[m.form]
  const shown = attempt.data
  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/learn`}>← Learning Lab</Link>
      </p>
      <h1>{m.title}</h1>
      <p className="muted">
        {m.skill} · {m.level} · {m.attempts ? `${m.attempts} attempt(s), best ${m.best_score}%` : 'not tried yet'}
      </p>
      <h2>Scenario</h2>
      <p style={{ whiteSpace: 'pre-wrap' }}>{m.scenario}</p>
      <h2>Your task</h2>
      <p>{m.task}</p>
      <details>
        <summary>Hints</summary>
        <ul>
          {m.hints.map((h) => (
            <li key={h}>{h}</li>
          ))}
        </ul>
        <p>
          Read more: <Link to={`/w/${workspaceId}/knowledge/${m.article}`}>the knowledge base article</Link>
        </p>
      </details>
      {Form ? (
        <Form key={m.best_attempt?.id ?? 'new'} data={m.data} initial={m.best_attempt?.answers} disabled={attempt.isPending} onSubmit={(a) => attempt.mutate(a)} />
      ) : (
        <p className="error">This mission's form isn't available in this version of the app.</p>
      )}
      <ErrorNote error={attempt.error} />
      {shown ? (
        <Feedback criteria={shown.criteria} score={shown.score} passed={shown.passed} xp={shown.xp_awarded} />
      ) : (
        m.best_attempt && <Feedback criteria={m.best_attempt.criteria} score={m.best_attempt.score} passed={m.best_attempt.passed} />
      )}
    </section>
  )
}
