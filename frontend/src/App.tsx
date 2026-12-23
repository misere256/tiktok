import ReadyClips from "./components/ReadyClips";
import Sidebar from "./components/Sidebar";
import LibraryPage from "./pages/LibraryPage";
import ProjectsPage from "./pages/ProjectsPage";
import SearchPage from "./pages/SearchPage";
import VideoPage from "./pages/VideoPage";
import { useRoute } from "./router";
import { useSystem } from "./system";

export default function App() {
  const route = useRoute();
  const sys = useSystem();
  const [section, ...rest] = route.path;

  let page;
  if (section === "video" && rest.length >= 2) {
    page = <VideoPage key={rest.join("/")} provider={rest[0]} videoId={rest[1]} />;
  } else if (section === "library") {
    const p = route.query.get("project");
    page = <LibraryPage filter={p === "none" ? "none" : Number(p) || null} />;
  } else if (section === "projects") {
    page = <ProjectsPage />;
  } else {
    page = <SearchPage query={route.query.get("q") ?? ""} />;
  }

  return (
    <div className={`layout ${section === "video" ? "editing" : ""}`}>
      <Sidebar section={section ?? "search"} />
      <main className="main">{page}</main>
      {sys.remote && <ReadyClips />}
    </div>
  );
}
