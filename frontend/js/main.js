/** QuizArena application bootstrap, audio init, invite preservation, and route registration. */

import { api } from "./api.js";
import { audioManager } from "./audio.js";
import { navigate, registerRoute, setFallbackRoute, startRouter } from "./router.js";
import { renderDuelScreen } from "./screens/duel.js";
import { renderExploreScreen } from "./screens/explore.js";
import { renderProfileScreen } from "./screens/profile.js";
import { renderQueueScreen } from "./screens/queue.js";
import { renderRankingsScreen } from "./screens/rankings.js";
import { renderResultsScreen } from "./screens/results.js";
import { renderRoomScreen } from "./screens/room.js";
import { renderSetupScreen } from "./screens/setup.js";
import { renderTopicScreen } from "./screens/topic.js";
import { escapeHtml, getState, setState } from "./store.js";

function guardAuth(handler) {
  return (params) => {
    if (!getState().authenticated) {
      return renderSetupScreen();
    }
    return handler(params);
  };
}

registerRoute("/", guardAuth(() => renderExploreScreen()));
registerRoute("/setup", () => renderSetupScreen());
registerRoute("/topic/:topicId", guardAuth(({ topicId }) => renderTopicScreen(topicId)));
registerRoute("/queue/:topicId", guardAuth(({ topicId }) => renderQueueScreen(topicId)));
registerRoute("/room/:code", guardAuth(({ code }) => renderRoomScreen(code)));
registerRoute("/match/:matchId", guardAuth(({ matchId }) => renderDuelScreen(matchId)));
registerRoute("/results/:matchId", guardAuth(({ matchId }) => renderResultsScreen(matchId)));
registerRoute("/rankings", guardAuth(() => renderRankingsScreen(null)));
registerRoute("/rankings/:topicId", guardAuth(({ topicId }) => renderRankingsScreen(topicId)));
registerRoute("/profile", guardAuth(() => renderProfileScreen()));

setFallbackRoute(
  guardAuth(() => {
    navigate("/", { replace: true });
    return null;
  })
);

async function bootstrap() {
  const main = document.getElementById("main-view");
  const urlParams = new URLSearchParams(window.location.search);
  const inviteCode = urlParams.get("invite")?.trim().toUpperCase() || null;

  audioManager.init();

  try {
    const session = await api.getSession();
    setState({
      authenticated: session.authenticated,
      player: session.player,
      avatars: session.avatars,
      topics: session.topics,
      summary: session.summary || null,
      active: session.active,
      pollIntervalMs: session.poll_interval_ms || 750,
      server_time_ms: session.server_time_ms,
      pendingInviteCode: inviteCode,
    });

    if (inviteCode && session.authenticated) {
      setState({ pendingInviteCode: null });
      window.history.replaceState({}, "", `/room/${encodeURIComponent(inviteCode)}`);
    }

    startRouter();
  } catch (err) {
    main.innerHTML = `
      <div class="narrow-container">
        <div class="panel-card stack-md">
          <h1 class="section-heading">Cannot reach QuizArena</h1>
          <div class="field-error" role="alert">${escapeHtml(err.message || "Server unavailable.")}</div>
          <div>
            <button type="button" class="qu-btn qu-btn-coral" id="retry-boot-btn">Retry</button>
          </div>
        </div>
      </div>
    `;
    main.querySelector("#retry-boot-btn").addEventListener("click", bootstrap);
  }
}

bootstrap();
