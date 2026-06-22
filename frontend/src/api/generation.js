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

// Importa y vectoriza un PNG (un piso). Para varios pisos se llama una vez por imagen.
export async function importPlanImage({ project_id, file }) {
  const fd = new FormData();
  fd.append("project_id", project_id);
  fd.append("plan_image", file);
  const { data } = await axios.post(
    "/api/generation/import/",
    fd,
    {
      withCredentials: true,
      headers: { "X-CSRFToken": getCookie("csrftoken") }, // axios pone el boundary multipart
      timeout: 0,
    }
  );
  return data;
}
