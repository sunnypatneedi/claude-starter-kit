#!/bin/bash

# Claude Starter Kit Installation Verification
# Run this script to verify your installation is complete

set -e

# Colors
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo ""
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║     Claude Starter Kit Installation Verification         ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo ""

# Loop mode must be on after Get Started.
LOOP_INSTALLED=0
if [ -f ".loops-with-receipts/manifest.json" ] || [ -f ".loops-with-receipts/LOOP-MODE.md" ] || [ -f ".loops-with-receipts/loop-mode.json" ] || [ -d ".claude" ]; then
    LOOP_INSTALLED=1
fi

if [ "$LOOP_INSTALLED" -eq 0 ]; then
    echo -e "${RED}x${NC} Loops with Receipts is not installed"
    echo -e "${YELLOW}  Run get-started.sh first${NC}"
    exit 1
fi

if [ -f ".loops-with-receipts/loop-mode.json" ] && python3 -c 'import json,sys; d=json.load(open(".loops-with-receipts/loop-mode.json")); sys.exit(0 if d.get("loop_mode")=="on" else 1)'; then
    echo -e "${GREEN}ok${NC} Loop mode is on"
else
    echo -e "${RED}x${NC} Installed but loop mode is off"
    echo -e "${YELLOW}  Run get-started.sh and approve the plan${NC}"
    exit 1
fi

if [ ! -d "receipts" ]; then
    echo -e "${RED}x${NC} receipts/ is missing"
    exit 1
fi
if ! ls receipts/*.jsonl >/dev/null 2>&1; then
    echo -e "${RED}x${NC} No receipt file in receipts/"
    exit 1
fi
echo -e "${GREEN}ok${NC} receipts/ has a receipt"

# Check if .claude directory exists
if [ -d ".claude" ]; then
    echo -e "${GREEN}ok${NC} .claude directory found"
else
    echo -e "${YELLOW}!${NC} .claude directory not found (optional for loop mode)"
fi

# Count agents
if [ -d ".claude/agents" ]; then
    agent_count=$(find .claude/agents -name "*.md" 2>/dev/null | wc -l | tr -d ' ')
    echo -e "${GREEN}✓${NC} Found $agent_count agents"

    # List categories
    if [ -d ".claude/agents/personal" ]; then
        personal_count=$(find .claude/agents/personal -name "*.md" 2>/dev/null | wc -l | tr -d ' ')
        echo -e "  ${BLUE}→${NC} Personal: $personal_count agents"
    fi
    if [ -d ".claude/agents/business" ]; then
        business_count=$(find .claude/agents/business -name "*.md" 2>/dev/null | wc -l | tr -d ' ')
        echo -e "  ${BLUE}→${NC} Business: $business_count agents"
    fi
    if [ -d ".claude/agents/engineering" ]; then
        engineering_count=$(find .claude/agents/engineering -name "*.md" 2>/dev/null | wc -l | tr -d ' ')
        echo -e "  ${BLUE}→${NC} Engineering: $engineering_count agents"
    fi
else
    echo -e "${YELLOW}!${NC} No agents directory found"
fi

# Count skills
if [ -d ".claude/skills" ]; then
    skill_count=$(find .claude/skills -name "*.md" 2>/dev/null | wc -l | tr -d ' ')
    echo -e "${GREEN}✓${NC} Found $skill_count skills"
else
    echo -e "${YELLOW}!${NC} No skills directory found"
fi

# Count hooks
if [ -d ".claude/hooks" ]; then
    hook_count=$(find .claude/hooks -name "*.md" 2>/dev/null | wc -l | tr -d ' ')
    echo -e "${GREEN}✓${NC} Found $hook_count hooks"
else
    echo -e "${YELLOW}!${NC} No hooks directory found"
fi

# Check for settings files
if [ -f ".claude/settings.json" ]; then
    echo -e "${GREEN}✓${NC} settings.json found"
else
    echo -e "${YELLOW}!${NC} settings.json not found"
fi

if [ -f ".claude/settings.local.json" ]; then
    echo -e "${GREEN}✓${NC} settings.local.json found (contains your secrets)"
else
    echo -e "${YELLOW}!${NC} settings.local.json not found"
    echo -e "${BLUE}  Create this file for your API tokens (see settings.local.json.example)${NC}"
fi

# Check for CLAUDE.md
if [ -f "CLAUDE.md" ]; then
    echo -e "${GREEN}✓${NC} CLAUDE.md found"
else
    echo -e "${YELLOW}!${NC} CLAUDE.md not found"
fi

# Check MCP configs
if [ -d ".claude/mcp" ]; then
    mcp_count=$(find .claude/mcp -name "*.json" 2>/dev/null | wc -l | tr -d ' ')
    echo -e "${GREEN}✓${NC} Found $mcp_count MCP server configurations"
else
    echo -e "${YELLOW}!${NC} No MCP configurations found"
fi

echo ""
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║                     Next Steps                            ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo ""

echo "1. Create .claude/settings.local.json for your API tokens:"
echo -e "   ${BLUE}cp .claude/settings.local.json.example .claude/settings.local.json${NC}"
echo ""

echo "2. Edit CLAUDE.md to customize for your project"
echo ""

echo "3. Try an agent in Claude Code:"
echo -e "   ${BLUE}/task \"help me plan my day\" --agent=productivity-coach${NC}"
echo ""

echo "4. Try a skill:"
echo -e "   ${BLUE}/daily-plan${NC}"
echo ""

echo "5. Enable hooks in .claude/settings.local.json for automation"
echo ""

echo -e "${GREEN}Installation verified successfully!${NC}"
echo ""
