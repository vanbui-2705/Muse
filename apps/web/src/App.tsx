import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ChannelAnalysisPage } from "./features/analysis/ChannelAnalysisPage";
import { AssetLibraryPage } from "./features/assets/AssetLibraryPage";
import { ChannelDetailPage } from "./features/channels/ChannelDetailPage";
import { ChannelListPage } from "./features/channels/ChannelListPage";
import { OperationsPage } from "./features/operations/OperationsPage";
import { P1IntelligencePage } from "./features/p1/P1IntelligencePage";
import { ProductionPage } from "./features/production/ProductionPage";
import { NewProjectPage } from "./features/projects/NewProjectPage";
import { ProjectsHubPage } from "./features/projects/ProjectsHubPage";
import { PublishPage } from "./features/publish/PublishPage";
import { FinalReviewPage } from "./features/review/FinalReviewPage";
import { ProjectScriptPage } from "./features/script/ProjectScriptPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { ChannelSkillEditorPage } from "./features/skills/ChannelSkillEditorPage";
import { SmartEditPage } from "./features/smart_edit/SmartEditPage";
import { WorkflowStudioPage } from "./features/workflows/WorkflowStudioPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/channels" replace />} />
        <Route path="/channels" element={<ChannelListPage />} />
        <Route path="/channels/:id" element={<ChannelDetailPage />} />
        <Route path="/channels/:id/analysis" element={<ChannelAnalysisPage />} />
        <Route path="/channels/:id/skills/:skillId" element={<ChannelSkillEditorPage />} />
        <Route path="/channels/:id/intelligence" element={<P1IntelligencePage />} />
        <Route path="/intelligence" element={<P1IntelligencePage />} />
        <Route path="/research" element={<P1IntelligencePage />} />
        <Route path="/strategy" element={<P1IntelligencePage />} />
        <Route path="/calendar" element={<P1IntelligencePage />} />
        <Route path="/analytics" element={<P1IntelligencePage />} />
        <Route path="/recommendations" element={<P1IntelligencePage />} />
        <Route path="/workflows" element={<WorkflowStudioPage />} />
        <Route path="/smart-edit" element={<SmartEditPage />} />
        <Route path="/assets" element={<AssetLibraryPage />} />
        <Route path="/operations" element={<OperationsPage />} />
        <Route path="/projects" element={<ProjectsHubPage />} />
        <Route path="/projects/new" element={<NewProjectPage />} />
        <Route path="/projects/:id/script" element={<ProjectScriptPage />} />
        <Route path="/projects/:id/production" element={<ProductionPage />} />
        <Route path="/projects/:id/review" element={<FinalReviewPage />} />
        <Route path="/projects/:id/publish" element={<PublishPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
