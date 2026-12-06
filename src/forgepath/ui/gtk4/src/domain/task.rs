use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum TaskState {
    Chat,
    PlanDraft,
    Queued,
    Planning,
    Coding,
    Testing,
    Reviewing,
    Fixing,
    ReadyForBranch,
    BranchSaved,
    MergeConflict,
    AwaitingUserMerge,
    Merged,
    Failed,
    Cancelled,
}

impl TaskState {
    pub fn is_terminal(&self) -> bool {
        matches!(self, Self::Merged | Self::Failed | Self::Cancelled)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TaskEvent {
    DraftPlan,
    SubmitRun,
    WorkerStarted,
    PlanOk,
    PatchOk,
    PatchNeedsRetry,
    TestsPassedNeedsReview,
    TestsPassedReady,
    TestsFailedRetry,
    ReviewApproved,
    ReviewChangesRequested,
    FixReady,
    BranchSaveOk,
    BranchSaveFailed,
    MergeCheckConflict,
    MergeConflictResolved,
    UserRequestedMerge,
    UserMerged,
    UserRejected,
    Cancel,
    Error,
    ResetToChat,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TransitionError {
    pub from: TaskState,
    pub event: TaskEvent,
    pub reason: &'static str,
}

impl std::fmt::Display for TransitionError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "invalid transition: {:?} + {:?} ({})", self.from, self.event, self.reason)
    }
}

impl std::error::Error for TransitionError {}

pub fn transition(from: TaskState, event: TaskEvent) -> Result<TaskState, TransitionError> {
    use TaskEvent::*;
    use TaskState::*;
    let to = match (from, event) {
        (Chat, DraftPlan) => PlanDraft,
        (Chat, SubmitRun) => Queued,
        (PlanDraft, SubmitRun) => Queued,
        (PlanDraft, ResetToChat) => Chat,
        (Queued, WorkerStarted) => Planning,
        (Queued, Cancel) => Cancelled,
        (Planning, PlanOk) => Coding,
        (Planning, Error) => Failed,
        (Coding, PatchOk) => Testing,
        (Coding, PatchNeedsRetry) => Coding,
        (Coding, Error) => Failed,
        (Testing, TestsPassedNeedsReview) => Reviewing,
        (Testing, TestsPassedReady) => ReadyForBranch,
        (Testing, TestsFailedRetry) => Fixing,
        (Testing, Error) => Failed,
        (Reviewing, ReviewApproved) => ReadyForBranch,
        (Reviewing, ReviewChangesRequested) => Fixing,
        (Reviewing, Error) => Failed,
        (Fixing, FixReady) => Testing,
        (Fixing, Error) => Failed,
        (ReadyForBranch, BranchSaveOk) => BranchSaved,
        (ReadyForBranch, BranchSaveFailed) => Failed,
        (BranchSaved, UserRequestedMerge) => AwaitingUserMerge,
        (BranchSaved, MergeCheckConflict) => MergeConflict,
        (MergeConflict, MergeConflictResolved) => Queued,
        (MergeConflict, Cancel) => Cancelled,
        (AwaitingUserMerge, UserMerged) => Merged,
        (AwaitingUserMerge, UserRejected) => Cancelled,
        (AwaitingUserMerge, MergeCheckConflict) => MergeConflict,
        (Failed, ResetToChat) => Chat,
        (Failed, SubmitRun) => Queued,
        (Cancelled, ResetToChat) => Chat,
        (Merged, ResetToChat) => Chat,
        (state, ev) => {
            return Err(TransitionError {
                from: state,
                event: ev,
                reason: "transition not allowed",
            })
        }
    };
    Ok(to)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TaskRecord {
    pub run_id: String,
    pub task_name: String,
    pub state: TaskState,
    pub repo: String,
    pub branch: Option<String>,
    pub prompt: String,
    pub last_error: Option<String>,
    pub updated_at: String,
}

impl TaskRecord {
    pub fn new(run_id: String, task_name: String, repo: String, prompt: String, now: String) -> Self {
        Self {
            run_id,
            task_name,
            state: TaskState::Chat,
            repo,
            branch: None,
            prompt,
            last_error: None,
            updated_at: now,
        }
    }

    pub fn apply(&mut self, event: TaskEvent, now: String) -> Result<TaskState, TransitionError> {
        let next = transition(self.state, event)?;
        self.state = next;
        self.updated_at = now;
        if !matches!(event, TaskEvent::Error) {
            // keep last_error unless overwritten by caller
        }
        Ok(next)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn happy_path_to_branch_saved() {
        let mut s = TaskState::Chat;
        for ev in [
            TaskEvent::DraftPlan,
            TaskEvent::SubmitRun,
            TaskEvent::WorkerStarted,
            TaskEvent::PlanOk,
            TaskEvent::PatchOk,
            TaskEvent::TestsPassedReady,
            TaskEvent::BranchSaveOk,
        ] {
            s = transition(s, ev).unwrap();
        }
        assert_eq!(s, TaskState::BranchSaved);
    }

    #[test]
    fn merge_requires_user_step() {
        let mut s = TaskState::BranchSaved;
        s = transition(s, TaskEvent::UserRequestedMerge).unwrap();
        assert_eq!(s, TaskState::AwaitingUserMerge);
        s = transition(s, TaskEvent::UserMerged).unwrap();
        assert_eq!(s, TaskState::Merged);
    }

    #[test]
    fn invalid_transition_is_rejected() {
        let err = transition(TaskState::Chat, TaskEvent::UserMerged).unwrap_err();
        assert_eq!(err.from, TaskState::Chat);
    }

    #[test]
    fn failed_can_retry() {
        let s = transition(TaskState::Failed, TaskEvent::SubmitRun).unwrap();
        assert_eq!(s, TaskState::Queued);
    }
}
