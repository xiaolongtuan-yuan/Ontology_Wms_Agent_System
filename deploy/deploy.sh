#!/usr/bin/env bash
# WMS Agent — 一键部署到 ECS Fargate
# 用法: bash deploy/deploy.sh [aws_profile] [region]

set -euo pipefail

AWS_PROFILE="${1:-default}"
AWS_REGION="${2:-ap-northeast-1}"
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --profile "$AWS_PROFILE" --query Account --output text)
ECR_REPO="wms-agent"
STACK_NAME="wms-agent-stack"
IMAGE_TAG="${3:-latest}"

echo "=========================================="
echo " WMS Agent ECS 部署"
echo " AWS Account: $AWS_ACCOUNT_ID"
echo " Region:      $AWS_REGION"
echo " Profile:     $AWS_PROFILE"
echo "=========================================="

# ── 0. 前置检查 ──
echo ""
echo "[0/5] 检查前置条件..."

if ! command -v docker &> /dev/null; then
    echo "❌ docker 未安装"
    exit 1
fi
if ! command -v aws &> /dev/null; then
    echo "❌ aws CLI 未安装"
    exit 1
fi

# ── 1. 存入密钥到 SSM ──
echo ""
echo "[1/5] 存入 DEEPSEEK_API_KEY 到 SSM Parameter Store..."

if [ -f .env ]; then
    source .env
fi

if [ -z "${DEEPSEEK_API_KEY:-}" ]; then
    echo "❌ 未设置 DEEPSEEK_API_KEY，请在 .env 文件或环境变量中设置"
    exit 1
fi

aws ssm put-parameter \
    --profile "$AWS_PROFILE" \
    --region "$AWS_REGION" \
    --name "/wms-agent/DEEPSEEK_API_KEY" \
    --type "SecureString" \
    --value "$DEEPSEEK_API_KEY" \
    --overwrite \
    --no-cli-pager

echo "✅ SSM 参数已更新"

# ── 2. 构建 Docker 镜像 ──
echo ""
echo "[2/5] 构建 Docker 镜像..."

docker build -t "$ECR_REPO:$IMAGE_TAG" .

echo "✅ 镜像构建完成"

# ── 3. 推送到 ECR ──
echo ""
echo "[3/5] 推送到 ECR..."

aws ecr get-login-password --profile "$AWS_PROFILE" --region "$AWS_REGION" | \
    docker login --username AWS --password-stdin "$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com"

aws ecr describe-repositories --profile "$AWS_PROFILE" --region "$AWS_REGION" \
    --repository-names "$ECR_REPO" &> /dev/null || \
    aws ecr create-repository --profile "$AWS_PROFILE" --region "$AWS_REGION" \
        --repository-name "$ECR_REPO"

ECR_URI="$AWS_ACCOUNT_ID.dkr.ecr.$AWS_REGION.amazonaws.com/$ECR_REPO"
docker tag "$ECR_REPO:$IMAGE_TAG" "$ECR_URI:$IMAGE_TAG"
docker push "$ECR_URI:$IMAGE_TAG"

echo "✅ 镜像已推送: $ECR_URI:$IMAGE_TAG"

# ── 4. 部署 CloudFormation ──
echo ""
echo "[4/5] 部署 CloudFormation 堆栈..."
echo "  需要 VPC + 子网，请确保 AWS 控制台中有默认 VPC"
echo "  如果没有，运行: aws ec2 create-default-vpc --profile $AWS_PROFILE --region $AWS_REGION"

# 获取默认 VPC 和子网
VPC_ID=$(aws ec2 describe-vpcs --profile "$AWS_PROFILE" --region "$AWS_REGION" \
    --filters "Name=isDefault,Values=true" --query "Vpcs[0].VpcId" --output text)

if [ "$VPC_ID" == "None" ] || [ -z "$VPC_ID" ]; then
    echo "❌ 未找到默认 VPC，请先创建或指定 VpcId"
    exit 1
fi

SUBNET_IDS=$(aws ec2 describe-subnets --profile "$AWS_PROFILE" --region "$AWS_REGION" \
    --filters "Name=vpc-id,Values=$VPC_ID" \
    --query "Subnets[*].SubnetId" --output text | tr '\t' ',')

echo "  VPC:  $VPC_ID"
echo "  Subnets: $SUBNET_IDS"

aws cloudformation deploy \
    --profile "$AWS_PROFILE" \
    --region "$AWS_REGION" \
    --stack-name "$STACK_NAME" \
    --template-file deploy/cloudformation.yml \
    --parameter-overrides \
        "VpcId=$VPC_ID" \
        "SubnetIds=$SUBNET_IDS" \
        "ImageTag=$IMAGE_TAG" \
    --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM \
    --no-fail-on-empty-changeset

echo "✅ CloudFormation 部署完成"

# ── 5. 获取访问地址 ──
echo ""
echo "[5/5] 获取访问地址..."

ALB_DNS=$(aws cloudformation describe-stacks \
    --profile "$AWS_PROFILE" \
    --region "$AWS_REGION" \
    --stack-name "$STACK_NAME" \
    --query "Stacks[0].Outputs[?OutputKey=='AlbDnsName'].OutputValue" \
    --output text)

echo ""
echo "=========================================="
echo " 🎉 部署完成！"
echo " 访问地址: http://$ALB_DNS"
echo " ECR 镜像: $ECR_URI:$IMAGE_TAG"
echo "=========================================="
