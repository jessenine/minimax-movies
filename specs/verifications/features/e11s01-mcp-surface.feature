@e11s01 @mcp
Feature: Read-only MCP stdio server and agent skill

  Scenario: SC-e11s01-P1-01 Initialize advertises tools capability and server version
    Given the MCP server receives initialize with a protocol version
    When it replies
    Then serverInfo is minimax-movies at the package version and capabilities.tools is an empty object

  Scenario: SC-e11s01-P1-02 Tools list exposes only read-only status, brief, plan and benchmark tools
    Given the client sends tools/list
    Then the tool set is movie_status, brief_check, plan_preview and benchmark_evaluate with object schemas

  Scenario: SC-e11s01-P1-03 Tool calls run the real gates and reports without rendering media
    Given a brief path or movie workspace
    When brief_check, plan_preview, movie_status or benchmark_evaluate is called
    Then brief gaps, deterministic plan summary, workspace states or benchmark aggregate are returned as JSON text

  Scenario: SC-e11s01-P1-04 Tool and protocol errors are structured and the server keeps serving
    Given an unknown tool, missing workspace or malformed JSON line
    Then the tool error is a result with isError true, unknown methods return -32601 and bad JSON returns -32700

@e11s02 @viewer
Feature: Minimal static storyboard viewer CLI

  Scenario: SC-e11s02-P1-01 Viewer renders escaped HTML with relative links for the workspace
    Given a movie workspace with plan, stills, shots and final cut
    When build_viewer runs
    Then index.html contains the escaped title/prompts/QA reason and relative still, clip, contact sheet and final video links

  Scenario: SC-e11s02-P1-02 Viewer fails closed without a plan and handles custom output paths
    Given a workspace without plan.yaml or a custom --out path
    Then missing plan raises ViewerError and custom output uses relative links from its folder

  Scenario: SC-e11s02-P2-01 Viewer CLI prints the generated path
    Given a movie workspace
    When viewer runs
    Then it exits 0, prints viewer: path and writes the HTML file

@e11s03 @release
Feature: 0.2.0 release packaging and tag

  Scenario: SC-e11s03-P2-01 Package version and changelog describe 0.2.0
    Given the released repository
    When version fields and CHANGELOG.md are read
    Then pyproject, package __version__ and changelog agree on 0.2.0 with evidence pointers

  Scenario: SC-e11s03-P2-02 Annotated v0.2.0 tag exists on the release commit
    Given the release commit on main
    When git tag -l v0.2.0 and git rev-parse --verify v0.2.0 are run
    Then the annotated tag resolves successfully
