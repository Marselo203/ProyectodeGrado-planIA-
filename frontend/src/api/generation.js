//frontend/src/api/generation.js
import axios from "axios";

function getCookie(name) {
  const m = document.cookie.match('(^|;)\\s*' + name + '\\s*=\\s*([^;]+)');
  return m ? m.pop() : "";
}

export async function requestPlanGeneration({ project_id, text, params, distribution_asset_id }) {
  const payload = { project_id, text, params, distribution_asset_id };
  const { data } = await axios.post(
    "/api/plans/generations/start/",
    payload,
    {
      withCredentials: true,
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken"),
      },
      timeout: 0, // Sin límite de tiempo
    }
  );
  return data;
}
