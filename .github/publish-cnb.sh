#!/usr/bin/env bash
set -euo pipefail
[[ "$RELEASE_TAG" =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]]
base="https://api.cnb.cool/$CNB_REPO/-/releases"
cd "$RUNNER_TEMP/package"
zip="xiaozhi-ai-launcher-v${RELEASE_TAG#v}.zip"
sha256sum --check "$zip.sha256"

api() {
  curl -fsS --connect-timeout 15 -H "Authorization: Bearer $CNB_TOKEN" \
    -H 'Accept: application/json' -H 'Content-Type: application/json' "$@"
}

# A tag push may arrive before a GitHub release exists.
meta=$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$RELEASE_TAG" 2>/dev/null || true)
if ! jq -e '.tag_name' <<< "$meta" > /dev/null 2>&1; then
  meta=$(jq -n --arg tag "$RELEASE_TAG" '{name:$tag,body:"完整仓库源码 ZIP 和 SHA-256 校验文件。运行环境和服务端源码需单独配齐。"}')
fi
payload=$(jq --arg tag "$RELEASE_TAG" '{name:(.name // $tag), body:(.body // ""), prerelease:(.prerelease // false)}' <<< "$meta")
id=''
for attempt in 1 2 3 4 5; do
  id=$(api "$base/tags/$RELEASE_TAG" 2>/dev/null | jq -r '.id // empty' || true)
  if [[ -z "$id" ]]; then
    create=$(jq --arg tag "$RELEASE_TAG" '. + {tag_name:$tag, make_latest:"legacy"}' <<< "$payload")
    id=$(api -X POST -d "$create" "$base" | jq -r '.id // empty' || true)
  fi
  [[ -n "$id" ]] && break
  sleep 10
done
[[ -n "$id" ]] || { echo '无法创建 CNB Release，请检查权限与标签同步状态'; exit 1; }
api -X PATCH -d "$payload" "$base/$id" > /dev/null

for file in "$zip" "$zip.sha256"; do
  size=$(stat -c %s "$file")
  data=$(jq -n --arg name "$file" --argjson size "$size" '{asset_name:$name,size:$size,overwrite:true}')
  upload=$(api -X POST -d "$data" "$base/$id/asset-upload-url")
  url=$(jq -er '.upload_url' <<< "$upload")
  verify=$(jq -r '.verify_url // empty' <<< "$upload")
  curl -fsS --proto '=https' --retry 3 -H 'Content-Type: application/octet-stream' \
    --upload-file "$file" "$url" -o /dev/null
  if [[ -n "$verify" ]]; then
    [[ "$verify" == https://api.cnb.cool/* ]] || { echo '未知的上传确认地址'; exit 1; }
    api -X POST "$verify" > /dev/null
  fi
  echo "Uploaded $file ($size bytes)"
done
api "$base/$id" | jq -e --arg name "$zip" \
  '[.assets[].name] | (index($name) != null and index($name + ".sha256") != null)'
